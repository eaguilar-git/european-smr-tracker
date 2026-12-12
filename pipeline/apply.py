"""Validate and write (docs/PIPELINE.md, "Daily flow" steps 7 and 8; "Safeguards"; "Audit trail").

Each proposed change is checked in code against the live workbook. A change that fails a hard check
is held (not written) with its reason. A change that passes is written at once, with a Sources row,
a Change log row and, for new records, a Coverage check row. Changes needing extra care are written
and flagged for the digest.
"""
import datetime as dt
import difflib
import re
import unicodedata

import requests
from openpyxl import load_workbook

import checks  # noqa: E402
from build_keys import MILESTONE_KEYS, MILESTONE_LABEL
from vocab import EUROPE, XLSX

GRADES = {"Binding", "Formal step", "Intent", "Setback"}
REVIEW_STATUS = {"Approved", "Completed", "Under way", "Requested", "Halted", "Suspended"}
LEVEL_LABEL = {1: "R&D", 2: "Pre-licensing", 3: "Design approved", 4: "Reference plant committed or building",
               5: "Reference plant operating"}
ORDERED = ["lic_filed", "permit_granted", "fid", "concrete", "operation"]
LICENSED_PLUS = {"permit_granted", "fid", "concrete", "operation"}
MAX_PER_RECORD, MAX_PER_RUN = 10, 40
POLICY_TOPICS = ["Nuclear law and stance", "State support for new build", "SMR plan"]
POLICY_COLS = ["country", "topic", "status", "strength", "detail", "date", "source_id", "checked_on"]
CHANGE_LOG = ["run_id", "changed_at", "sheet", "record_id", "field", "old_value", "new_value", "rule",
              "source_id", "supporting_quote", "flag"]
# Approximate country centres for new records; flagged so the location is checked.
def _span(d):
    """A workbook date (YYYY, YYYY-MM or YYYY-MM-DD, or a date) as the first and last day it can mean."""
    d = str(d or "")[:10]
    try:
        if len(d) == 10:
            x = dt.date.fromisoformat(d)
            return x, x
        if len(d) == 7:
            a = dt.date.fromisoformat(d + "-01")
            return a, (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        if len(d) == 4:
            return dt.date(int(d), 1, 1), dt.date(int(d), 12, 31)
    except ValueError:
        pass
    return None


def _near(a, b, days):
    """True when two dates (of any precision) can be within `days` of each other."""
    sa, sb = _span(a), _span(b)
    if not sa or not sb:
        return False
    return sa[0] - dt.timedelta(days=days) <= sb[1] and sb[0] - dt.timedelta(days=days) <= sa[1]


def geocode(site, country):
    """Map location of a named site, from OpenStreetMap's Nominatim service (one request, no key needed).
    Returns (lat, lon) rounded to 2 decimals, or None when the place cannot be found."""
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search",
                         params={"q": f"{site}, {country}", "format": "json", "limit": 1},
                         headers={"User-Agent": "european-smr-tracker/1.0 (+https://github.com/eaguilar-git/european-smr-tracker)"},
                         timeout=20)
        hit = r.json()[0] if r.status_code == 200 and r.json() else None
        return (round(float(hit["lat"]), 2), round(float(hit["lon"]), 2)) if hit else None
    except Exception:  # noqa: BLE001  no location found: the caller falls back and flags it
        return None


CENTRE = {"Austria": (47.6, 14.1), "Belgium": (50.6, 4.6), "Bulgaria": (42.7, 25.3), "Croatia": (45.1, 15.6),
          "Czechia": (49.8, 15.5), "Denmark": (56.0, 9.5), "Estonia": (58.7, 25.5), "Finland": (62.5, 26.0),
          "France": (46.6, 2.4), "Germany": (51.1, 10.4), "Greece": (39.1, 22.0), "Hungary": (47.2, 19.4),
          "Ireland": (53.2, -8.0), "Italy": (42.8, 12.6), "Latvia": (56.9, 24.6), "Lithuania": (55.3, 23.9),
          "Netherlands": (52.1, 5.3), "Norway": (61.0, 9.0), "Poland": (52.0, 19.4), "Portugal": (39.6, -8.0),
          "Romania": (45.9, 24.9), "Serbia": (44.0, 20.9), "Slovakia": (48.7, 19.5), "Slovenia": (46.1, 14.8),
          "Spain": (40.2, -3.6), "Sweden": (60.1, 15.6), "Switzerland": (46.8, 8.2), "Turkey": (39.0, 35.2),
          "Ukraine": (49.0, 31.4), "United Kingdom": (53.5, -1.8)}


def norm(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    s = re.sub(r"[‘’“”\"'`]", "", s)
    return re.sub(r"[^\w%.,]+", " ", s).strip()


def valid_date(d, today):
    if not re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", d or ""):
        return False
    full = d if len(d) == 10 else d + "-01"
    try:
        return dt.date.fromisoformat(full) <= today
    except ValueError:
        return False


class Workbook:
    def __init__(self, path=XLSX):
        self.path = path
        self.wb = load_workbook(path)
        if "Change log" not in self.wb.sheetnames:
            ws = self.wb.create_sheet("Change log")
            ws.append(CHANGE_LOG)

    def hdr(self, sheet):
        return [c.value for c in self.wb[sheet][1]]

    def rows(self, sheet):
        h = self.hdr(sheet)
        return [(r, {h[i]: r[i].value for i in range(len(h))}) for r in self.wb[sheet].iter_rows(min_row=2)
                if r[0].value not in (None, "")]

    def find(self, sheet, **kw):
        return [(r, d) for r, d in self.rows(sheet) if all(str(d.get(k)) == str(v) for k, v in kw.items())]

    def append(self, _sheet, **vals):
        self.wb[_sheet].append([vals.get(k) for k in self.hdr(_sheet)])

    def save(self):
        self.wb.save(self.path)


class Applier:
    def __init__(self, wbk, run_id, today):
        self.w, self.run_id, self.today = wbk, run_id, today
        self.per_record, self.written, self.held, self.flags = {}, [], [], []

    # ---------- sources ----------
    def source_id(self, item, org):
        for _, d in self.w.rows("Sources"):
            if d.get("url") and d["url"].rstrip("/") == (item["url"] or "").rstrip("/"):
                return d["source_id"]
        base = re.sub(r"[^A-Z0-9]", "", (item["source"] or "SRC").upper())[:10] or "SRC"
        n, ids = 1, {d["source_id"] for _, d in self.w.rows("Sources")}
        while f"{base}_{self.today:%Y%m%d}_{n}" in ids:
            n += 1
        sid = f"{base}_{self.today:%Y%m%d}_{n}"
        self.w.append("Sources", source_id=sid, organisation=org or item["source_name"],
                      title=item["title"], url=item["url"], document_date=item.get("published") or "")
        return sid

    # ---------- checks ----------
    def check(self, item, ch, f, text):
        op, rid = ch["op"], ch["record_id"]
        if checks.was_rejected(rid, op, item.get("url")):
            return "A reviewer undid this change from this source before"
        if item["tier"] > 3:
            return "Source is Tier 4 (discovery only)"
        q = norm(ch.get("supporting_quote"))
        if len(q) < 20 or q not in norm(text):
            return "Supporting quote not found in the source text"
        if self.per_record.get(rid, 0) >= MAX_PER_RECORD:
            return f"More than {MAX_PER_RECORD} changes to one record in a run"
        if len(self.written) >= MAX_PER_RUN:
            return f"More than {MAX_PER_RUN} changes in one run"
        projects = {d["id"]: d for _, d in self.w.rows("Projects")}
        designs = {d["design_id"]: d for _, d in self.w.rows("Designs")}
        met = {(d["id"], d["milestone_key"]): d for _, d in self.w.rows("Milestones")}
        date = f.get("date", "")
        if "date" in f and not valid_date(date, self.today):
            return f"Date '{date}' is not YYYY-MM(-DD) on or before {self.today}"
        if op in ("add_milestone", "remove_milestone", "set_project_field") and rid not in projects:
            return f"Unknown project id {rid}"
        if op in ("add_design_milestone", "add_design_review", "set_design_review") and rid not in designs:
            return f"Unknown design id {rid}"
        if op == "add_milestone":
            k = f.get("key")
            if k not in MILESTONE_KEYS:
                return f"Unknown milestone key {k}"
            if (rid, k) in met:
                return f"Milestone {k} already met for {rid}"
            if k in ORDERED:
                i = ORDERED.index(k)
                for e in ORDERED[:i]:
                    m = met.get((rid, e))
                    if m and m.get("date") and str(m["date"]) > date:
                        return f"{k} dated before {e}"
        if op == "remove_milestone" and (rid, f.get("key")) not in met:
            return f"Milestone {f.get('key')} is not met for {rid}"
        if op == "set_project_field":
            from extract import PROJECT_FIELDS
            bad = [k for k in f if k not in PROJECT_FIELDS]
            if bad:
                return "Fields not allowed: " + ", ".join(bad)
            if "financing_level" in f and f["financing_level"] not in {"0", "1", "2", "3", "4"}:
                return "financing_level must be 0 to 4"
            if "vendor_commitment" in f and f["vendor_commitment"] not in {"Contract", "Agreement", ""}:
                return "vendor_commitment must be Contract, Agreement or empty"
            if "design_id" in f and f["design_id"] not in designs:
                return f"Unknown design id {f['design_id']}"
            if "status" in f and f["status"] not in {"Active", "Withdrawn"}:
                return "status must be Active or Withdrawn"
            if all(str(projects[rid].get(k) or "") == v for k, v in f.items()):
                return "No change: values already held"
        if op == "add_update":
            if f.get("linked_type") not in ("Project", "Design"):
                return "linked_type must be Project or Design"
            pool = projects if f["linked_type"] == "Project" else designs
            if rid not in pool:
                return f"Unknown {f['linked_type'].lower()} id {rid}"
            if f.get("grade") not in GRADES:
                return "grade must be Binding, Formal step, Intent or Setback"
            if not f.get("update"):
                return "Empty update text"
            if self.w.find("Updates", id=rid, date=date, update=f["update"]):
                return "Duplicate update"
            # The same event is often reported by several outlets in different words: a tangible update (binding,
            # formal step, setback) of the same grade on the same record within three weeks is held as a likely repeat.
            if f["grade"] != "Intent":
                for _, d in self.w.find("Updates", id=rid, grade=f["grade"]):
                    if _near(d.get("date"), date, 21):
                        return f"Likely the same event as the {f['grade'].lower()} already recorded for {d.get('date')}"
        if op == "add_design_milestone":
            try:
                lvl = int(f.get("level", ""))
            except ValueError:
                return "level must be 1 to 5"
            if lvl not in LEVEL_LABEL:
                return "level must be 1 to 5"
            if self.w.find("Design milestones", design_id=rid, level=lvl):
                return f"{rid} already has a level {lvl} milestone"
        if op in ("add_design_review", "set_design_review"):
            if f.get("status") not in REVIEW_STATUS:
                return "Review status not allowed"
            exists = self.w.find("Design reviews", design_id=rid, country=f.get("country"))
            if op == "add_design_review" and exists:
                return "Review already listed: use set_design_review"
            if op == "set_design_review" and len(exists) != 1:
                return "No single review to update for that design and country"
        if op == "new_project":
            if not re.fullmatch(r"[A-Z]{2}-[A-Z0-9]{2,12}", rid) or rid in projects:
                return f"New project id {rid} is not valid or already exists"
            if f.get("country") not in EUROPE:
                return f"Country {f.get('country')} is not in scope"
            if f.get("design_id", "none") not in designs:
                return f"Unknown design id {f.get('design_id')}"
            # Capture rule: a record is a duplicate only when it matches an existing one on developer, site and
            # design (one developer can run several projects), or when the project names are near-identical.
            def like(a, b):
                a, b = norm(a or ""), norm(b or "")
                return bool(a and b) and (a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.85)
            for d in projects.values():
                if d.get("country") != f.get("country"):
                    continue
                if difflib.SequenceMatcher(None, norm(f.get("project") or ""), norm(d.get("project") or "")).ratio() >= 0.85 \
                        or (like(f.get("developer_or_owner"), d.get("developer_or_owner"))
                            and (f.get("design_id") or "none") == (d.get("design_id") or "none")
                            and like(f.get("site"), d.get("site"))):
                    return f"Possible duplicate of {d['id']}"
        if op == "set_policy":
            if rid not in EUROPE:
                return f"Country {rid} is not in scope"
            if f.get("topic") not in POLICY_TOPICS:
                return "topic must be Nuclear law and stance, State support for new build, or SMR plan"
            if f.get("strength") not in {"0", "1", "2"}:
                return "strength must be 0, 1 or 2"
            if not f.get("status") or not f.get("detail"):
                return "status and detail are needed"
            if "Policy" in self.w.wb.sheetnames:
                for _, d in self.w.find("Policy", country=rid, topic=f["topic"]):
                    if str(d.get("status")) == f["status"] and str(d.get("strength")) == f["strength"]:
                        return "No change: that policy status is already held"
                    if d.get("date") and date and str(d["date"]) > date:
                        return f"Older than the policy item already held ({d['date']})"
        if op == "new_design":
            if not re.fullmatch(r"[a-z0-9-]{3,30}", rid) or rid in designs:
                return f"New design id {rid} is not valid or already exists"
            for d in designs.values():
                if difflib.SequenceMatcher(None, norm(f.get("design")), norm(d.get("design"))).ratio() >= 0.85:
                    return f"Possible duplicate of design {d['design_id']}"
        return None

    def flag_for(self, item, ch, f):
        op, out = ch["op"], []
        if op == "add_milestone" and f.get("key") in LICENSED_PLUS:
            out.append("moves a project to Licensed to build or further")
        if op == "add_design_milestone" and int(f.get("level", 0)) >= 3:
            out.append("moves a design to level 3 or higher")
        if op == "remove_milestone" or (op == "add_update" and f.get("grade") == "Setback"):
            out.append("setback or removal")
        if item["tier"] == 3:
            out.append("rests on trade press only")
        if op == "new_project":
            countries = {d.get("country") for _, d in self.w.rows("Projects")}
            out.append("new record")
            if f.get("country") not in countries:
                out.append("new country")
        if op == "new_design":
            out.append("new design")
        if op == "set_policy":
            out.append("changes a country's policy")
        return "; ".join(out)

    # ---------- writes ----------
    def log(self, sheet, rid, field, old, new, ch, sid, flag):
        self.w.append("Change log", run_id=self.run_id, changed_at=self.today.isoformat(), sheet=sheet,
                      record_id=rid, field=field, old_value=old, new_value=new, rule=ch.get("rule"),
                      source_id=sid, supporting_quote=ch.get("supporting_quote"), flag=flag)

    def write(self, item, ch, f, sid, flag):
        op, rid, w = ch["op"], ch["record_id"], self.w
        if op == "add_milestone":
            w.append("Milestones", id=rid, milestone_key=f["key"], milestone=MILESTONE_LABEL[f["key"]], met="Yes",
                     date=f.get("date") or None, note=f.get("note"), source_id=sid)
            self.log("Milestones", rid, f["key"], "", f"met {f.get('date', '')}", ch, sid, flag)
        elif op == "remove_milestone":
            ws = w.wb["Milestones"]
            for r, d in w.find("Milestones", id=rid, milestone_key=f["key"]):
                ws.delete_rows(r[0].row, 1)
                self.log("Milestones", rid, f["key"], f"met {d.get('date') or ''}", "removed: " + (f.get("note") or ""), ch, sid, flag)
        elif op == "set_project_field":
            (r, d), = w.find("Projects", id=rid)
            h = w.hdr("Projects")
            if f.get("site") and f["site"] != d.get("site"):  # the map pin and the project name follow the site
                ll = geocode(f["site"], d.get("country"))
                if ll:
                    for k, v in zip(("lat", "lon"), ll):
                        self.log("Projects", rid, k, d.get(k), v, ch, sid, flag)
                        r[h.index(k)].value = v
                else:
                    self.flags.append(dict(record_id=rid, op=op, fields={"site": f["site"]}, item=item["url"],
                                           flag="site changed but its map location could not be found; pin not moved"))
                old_site = (d.get("site") or "").split(",")[0].split(";")[0].strip()
                name = d.get("project") or ""
                if old_site and len(old_site) > 3 and old_site in name:
                    new = name.replace(old_site, f["site"])
                    r[h.index("project")].value = new
                    self.log("Projects", rid, "project", name, new, ch, sid, flag)
            for k, v in f.items():
                val = int(v) if k in ("financing_level", "units") and v.isdigit() else (float(v) if k == "total_mwe" and v else v)
                r[h.index(k)].value = val
                self.log("Projects", rid, k, d.get(k), val, ch, sid, flag)
            if "financing_level" in f or "financing_note" in f:
                r[h.index("financing_source")].value = sid
        elif op == "add_update":
            w.append("Updates", id=rid, linked_type=f["linked_type"], date=f.get("date"), grade=f["grade"],
                     update=f["update"], source_id=sid)
            self.log("Updates", rid, "update", "", f"{f['grade']}: {f['update']}", ch, sid, flag)
        elif op == "add_design_milestone":
            lvl = int(f["level"])
            w.append("Design milestones", design_id=rid, level=lvl, level_label=LEVEL_LABEL[lvl], met="Yes",
                     date=f.get("date"), note=f.get("note"), source_id=sid)
            self.log("Design milestones", rid, f"level {lvl}", "", f.get("date"), ch, sid, flag)
        elif op in ("add_design_review", "set_design_review"):
            vals = dict(design_id=rid, country=f.get("country"), regulator=f.get("regulator"),
                        step_no=int(f["step_no"]) if str(f.get("step_no", "")).isdigit() else None,
                        status=f["status"], date=f.get("date"), note=f.get("note"), source_id=sid)
            old = ""
            if op == "set_design_review":
                (r, d), = w.find("Design reviews", design_id=rid, country=f.get("country"))
                old = f"{d.get('step_no')} {d.get('status')}"
                h = w.hdr("Design reviews")
                for k, v in vals.items():
                    if v not in (None, ""):
                        r[h.index(k)].value = v
            else:
                w.append("Design reviews", **vals)
            self.log("Design reviews", rid, f.get("country"), old, f"{vals['step_no']} {vals['status']}", ch, sid, flag)
        elif op == "new_project":
            ll = geocode(f.get("site"), f["country"]) if f.get("site") else None
            lat, lon = ll or CENTRE.get(f["country"], (50.0, 10.0))
            w.append("Projects", id=rid, country=f["country"], project=f.get("project"),
                     developer_or_owner=f.get("developer_or_owner"), design_id=f.get("design_id") or "none",
                     design_as_reported=f.get("design_as_reported"), project_type=f.get("project_type") or "Commercial",
                     site=f.get("site") or "None", lat=lat, lon=lon, end_use=f.get("end_use"), financing_level=0,
                     status="Active", origin=f"Added (pipeline {self.today})", notes=f.get("notes"))
            w.append("Coverage check", candidate=f.get("project"), country=f["country"], kind="Project or signal",
                     seen_in=item["source_name"], primary_source_id=sid, decision="Added", tracker_record=rid,
                     notes="Added by the daily pipeline", checked_on=self.today.isoformat())
            self.log("Projects", rid, "new record", "", f.get("project"), ch, sid, flag)
        elif op == "set_policy":
            if "Policy" not in w.wb.sheetnames:
                w.wb.create_sheet("Policy").append(POLICY_COLS)
            vals = dict(country=rid, topic=f["topic"], status=f["status"], strength=int(f["strength"]), detail=f["detail"],
                        date=f.get("date") or None, source_id=sid, checked_on=self.today.isoformat())
            old = w.find("Policy", country=rid, topic=f["topic"])
            if old:
                (r, d), = old[:1]
                h = w.hdr("Policy")
                for k, v in vals.items():
                    r[h.index(k)].value = v
                self.log("Policy", rid, f["topic"], d.get("status"), f["status"], ch, sid, flag)
            else:
                w.append("Policy", **vals)
                self.log("Policy", rid, f["topic"], "", f["status"], ch, sid, flag)
        elif op == "new_design":
            w.append("Designs", design_id=rid, design=f.get("design"), vendor=f.get("vendor"),
                     technology=f.get("technology"), application=f.get("application"),
                     mwe_per_unit=float(f["mwe_per_unit"]) if re.fullmatch(r"\d+(\.\d+)?", f.get("mwe_per_unit", "")) else None,
                     note=f.get("note"))
            w.append("Coverage check", candidate=f.get("design"), country="", kind="Design", seen_in=item["source_name"],
                     primary_source_id=sid, decision="Added", tracker_record=rid,
                     notes="Added by the daily pipeline", checked_on=self.today.isoformat())
            self.log("Designs", rid, "new record", "", f.get("design"), ch, sid, flag)

    def apply_item(self, item, result, text):
        """Validate and write every change for one item. Returns the per-change outcomes."""
        outcomes, sid = [], None
        for ch in result.get("changes", []):
            f = {x["name"]: (x["value"] or "").strip() for x in ch.get("fields", [])}
            if ch["op"] in ("add_milestone", "add_update", "add_design_milestone", "add_design_review",
                            "set_design_review") and not f.get("date") and result.get("event_date"):
                f["date"] = result["event_date"]
            why = self.check(item, ch, f, text)
            entry = {"op": ch["op"], "record_id": ch["record_id"], "fields": f, "quote": ch.get("supporting_quote")}
            if why:
                entry["outcome"] = "held: " + why
                self.held.append(dict(entry, item=item["url"]))
            else:
                sid = sid or self.source_id(item, result.get("source_organisation"))
                flag = self.flag_for(item, ch, f)
                spec = checks.undo_spec(self.w, ch["op"], ch["record_id"], f) if checks.needs_check(flag) else None
                self.write(item, ch, f, sid, flag)
                if spec is not None:
                    from weekly_digest import say
                    entry["check_no"] = checks.add(self.w, self.run_id, self.today, ch["record_id"], ch["op"],
                                                   say({"op": ch["op"], "fields": f}), flag, sid, spec, item["url"])
                self.per_record[ch["record_id"]] = self.per_record.get(ch["record_id"], 0) + 1
                entry.update(outcome="written", source_id=sid, flag=flag)
                self.written.append(dict(entry, item=item["url"]))
                if flag:
                    self.flags.append(dict(entry, item=item["url"]))
            outcomes.append(entry)
        return outcomes

    def stamp(self):
        """Move the data date forward when anything was written."""
        if not self.written:
            return
        for r in self.w.wb["Read me"].iter_rows():
            if r[0].value == "As of":
                r[1].value = self.today.isoformat()
