"""Model pass: match, classify and extract (docs/PIPELINE.md, "Daily flow", steps 4 to 6).

For each item that passed the keyword screen, Claude reads the article with the records it may
touch and the capture rules from docs/PIPELINE.md, and returns proposed changes as structured JSON.
The model only reads and classifies. validate.py checks every change in code and write.py applies it.
"""
import json
import os
import re

import anthropic

from collect import fetch_article  # noqa: F401  (kept here for older imports)
from vocab import XLSX

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = "claude-opus-5-5"
ARTICLE_CHARS = 14000

OPS = ["add_milestone", "remove_milestone", "set_project_field", "add_update", "add_design_milestone",
       "add_design_review", "set_design_review", "new_project", "new_design", "set_policy"]

# Fields the model may set. Everything else in the workbook is computed by the build or kept by hand.
PROJECT_FIELDS = ["site", "design_id", "design_as_reported", "units", "total_mwe", "units_note", "end_use",
                  "offtaker", "target_operation_stated", "financing_level", "financing_note",
                  "status", "vendor_commitment", "notes", "next_milestone", "developer_or_owner"]

SCHEMA = {
    "type": "object",
    "properties": {
        "relevant": {"type": "boolean"},
        "reason": {"type": "string"},
        "event_date": {"type": "string"},
        "source_organisation": {"type": "string"},
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "op": {"type": "string", "enum": OPS},
                    "record_id": {"type": "string"},
                    "rule": {"type": "string"},
                    "fields": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"name": {"type": "string"}, "value": {"type": "string"}},
                            "required": ["name", "value"],
                            "additionalProperties": False,
                        },
                    },
                    "supporting_quote": {"type": "string"},
                },
                "required": ["op", "record_id", "rule", "fields", "supporting_quote"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["relevant", "reason", "event_date", "source_organisation", "changes"],
    "additionalProperties": False,
}


def _section(md, title):
    m = re.search(r"^## " + re.escape(title) + r".*?(?=^## |\Z)", md, flags=re.S | re.M)
    return m.group(0).strip() if m else ""


def load_rules():
    with open(os.path.join(ROOT, "docs", "PIPELINE.md"), encoding="utf-8") as f:
        md = f.read()
    return "\n\n".join(_section(md, t) for t in ["Purpose and principles", "Relevance filter", "Capture rules"])


SYSTEM_TEMPLATE = """You maintain the European SMR Pipeline Tracker, a sourced dataset of small modular reactor projects, signals and designs in Europe.

You read one news item at a time and decide which changes, if any, the tracker's workbook needs. Apply the rules below exactly. They are the same rules a human editor follows.

{rules}

How to answer
- relevant: false if the item fails the relevance filter or contains no new, dated, sourced fact for the tracker. Then return no changes.
- event_date: the date the step happened (YYYY-MM-DD, or YYYY-MM if only the month is stated), not the article date. Empty if none.
- source_organisation: who published the item (for example "World Nuclear News").
- One change per fact. Never infer: every field value must be stated in the article. supporting_quote must copy, word for word, the sentence from the article that supports the change.
- Do not repeat what the records below already hold. A milestone that is already met is not added again unless the article corrects its date or note (use set_project_field or add_update instead).
- Use only record ids, design ids and milestone keys that appear in the context, except for new_project and new_design.

Operations and their fields (field names must match exactly)
- add_milestone: record_id = project id; fields: key (one of {keys}), date, note.
- remove_milestone: record_id = project id; fields: key, note (why, for example the site was dropped).
- set_project_field: record_id = project id; fields: one or more of {pfields}. financing_level is 0 to 4. vendor_commitment is Contract, Agreement or empty.
- add_update: record_id = project id or design id; fields: linked_type (Project or Design), date, grade (Binding, Formal step, Intent or Setback), update (one plain sentence).
- add_design_milestone: record_id = design id; fields: level (1 to 5), date, note.
- add_design_review: record_id = design id; fields: country, regulator, step_no, status (Approved, Completed, Under way, Requested, Halted or Suspended), date, note.
- set_design_review: as add_design_review, for a review already listed for that design and country.
- new_project: record_id = a new id in the style COUNTRYCODE-SHORTNAME (for example SE-AVRO); fields: country, project, developer_or_owner, design_id (an existing design id or none), design_as_reported, project_type (Commercial or Demonstrator), site (or None), end_use, notes. Then add its dev, site and design milestones with add_milestone in the same answer.
- set_policy: record_id = the country name as listed in policy_in_these_countries; fields: topic (Nuclear law and stance, State support for new build, or SMR plan), status (two to five words, for example "State aid approved"), strength (2 = in place, 1 = partial or in progress, 0 = none or against), detail (one plain sentence), date. Use it only when a national law, decision, support scheme or SMR strategy is adopted, changed or dropped; it replaces that country's row for the topic.
- new_design: record_id = a new lower-case id; fields: design, vendor, technology, application, mwe_per_unit (or empty), note. Then add its design milestones.

Notes are one plain sentence in British spelling with no em dashes."""


def system_prompt():
    from build_keys import MILESTONE_KEYS
    return SYSTEM_TEMPLATE.format(rules=load_rules(), keys=", ".join(MILESTONE_KEYS), pfields=", ".join(PROJECT_FIELDS))


def record_context(wb_rows, matches, countries):
    """The records the model may touch: matched projects and designs in full, plus a short index of
    every record in the same countries (so it can spot an existing record instead of creating a new one)."""
    pids = {m.split(":", 1)[1] for m in matches if m.startswith("project:")}
    dids = {m.split(":", 1)[1] for m in matches if m.startswith(("design:", "vendor:"))}
    projects = [p for p in wb_rows["Projects"] if p["id"] in pids]
    for p in projects:
        if p.get("design_id"):
            dids.add(p["design_id"])
    keep = ["id", "country", "project", "developer_or_owner", "design_id", "project_type", "site", "units",
            "total_mwe", "financing_level", "financing_note", "status", "vendor_commitment", "stage"]
    ctx = {
        "projects": [{k: p.get(k) for k in keep} | {"milestones_met": [
            {k: m.get(k) for k in ("milestone_key", "date", "note")} for m in wb_rows["Milestones"] if m["id"] == p["id"]]}
            for p in projects],
        "designs": [{k: d.get(k) for k in ("design_id", "design", "vendor", "technology", "maturity_level")}
                    | {"design_milestones": [{k: m.get(k) for k in ("level", "date", "note")}
                                             for m in wb_rows["Design milestones"] if m["design_id"] == d["design_id"]],
                       "design_reviews": [{k: r.get(k) for k in ("country", "regulator", "step_no", "status", "date")}
                                          for r in wb_rows["Design reviews"] if r["design_id"] == d["design_id"]]}
                    for d in wb_rows["Designs"] if d["design_id"] in dids],
        "other_records_in_these_countries": [
            {"id": p["id"], "project": p.get("project"), "developer": p.get("developer_or_owner"), "design_id": p.get("design_id")}
            for p in wb_rows["Projects"] if p.get("country") in countries and p["id"] not in pids],
        "all_design_ids": [d["design_id"] for d in wb_rows["Designs"]],
        "policy_in_these_countries": [{k: r.get(k) for k in ("country", "topic", "status", "strength", "detail", "date")}
                                      for r in wb_rows.get("Policy", []) if r.get("country") in countries],
    }
    return json.dumps(ctx, ensure_ascii=False, default=str)


def load_rows(xlsx=XLSX):
    from openpyxl import load_workbook
    wb = load_workbook(xlsx, read_only=True, data_only=True)
    out = {}
    for name in ["Projects", "Milestones", "Designs", "Design milestones", "Design reviews", "Sources", "Policy"]:
        if name not in wb.sheetnames:
            continue
        it = wb[name].iter_rows(values_only=True)
        hdr = list(next(it))
        out[name] = [dict(zip(hdr, r)) for r in it if r and r[0] not in (None, "")]
    return out


class Extractor:
    def __init__(self, client=None):
        self.client = client or anthropic.Anthropic()
        self.system = system_prompt()

    def extract(self, item, article_text, context_json):
        user = (f"News item\nSource: {item['source_name']} (tier {item['tier']})\nURL: {item['url']}\n"
                f"Feed date: {item.get('published') or 'unknown'}\nTitle: {item['title']}\n\n"
                f"Article text:\n{(article_text or item.get('summary') or '')[:ARTICLE_CHARS]}\n\n"
                f"Tracker records this item may touch (JSON):\n{context_json}")
        resp = self.client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=[{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
        )
        if resp.stop_reason == "refusal":
            return {"error": "refused", "relevant": False, "changes": []}
        if resp.stop_reason == "max_tokens":
            return {"error": "output cut off", "relevant": False, "changes": []}
        text = next((b.text for b in resp.content if b.type == "text"), "")
        out = json.loads(text)
        out["usage"] = {"input": resp.usage.input_tokens, "output": resp.usage.output_tokens,
                        "cache_read": getattr(resp.usage, "cache_read_input_tokens", 0) or 0}
        return out
