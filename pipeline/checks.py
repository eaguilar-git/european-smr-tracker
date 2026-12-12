"""Reviewer checks: changes that need a second look, and how the reviewer clears or undoes them.

When the pipeline writes a change that moves a design or project a long way, removes something,
records a setback or adds a record, it also adds a numbered row to the workbook's "Checks" sheet.
The row carries an `undo` recipe (JSON), taken before the change was written, so the change can be
reversed exactly. The manager's weekly email lists every open check by number; the manager replies
"ok 1 3" to confirm or "wrong 2" to undo (pipeline/replies.py). An undone change is logged in the
Change log and remembered in pipeline/state/rejected.json so the pipeline does not write it again
from the same source.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REJECTED = os.path.join(ROOT, "pipeline", "state", "rejected.json")
SHEET = "Checks"
COLS = ["check_no", "flagged_on", "run_id", "record_id", "op", "summary", "why", "source_id", "status",
        "resolved_on", "resolution", "undo"]
ROUTINE = "rests on trade press only"  # shown in the dashboard's evidence tiers; not a check


def needs_check(flag):
    return any(x and x != ROUTINE for x in (flag or "").split("; "))


def why(flag):
    return "; ".join(x for x in (flag or "").split("; ") if x and x != ROUTINE)


def ensure(wbk):
    if SHEET not in wbk.wb.sheetnames:
        ws = wbk.wb.create_sheet(SHEET)
        ws.append(COLS)


def undo_spec(wbk, op, rid, f):
    """How to reverse this change; read BEFORE it is written."""
    if op == "add_milestone":
        return {"delete": [["Milestones", {"id": rid, "milestone_key": f.get("key")}]]}
    if op == "remove_milestone":
        return {"insert": [["Milestones", d] for _, d in wbk.find("Milestones", id=rid, milestone_key=f.get("key"))]}
    if op == "set_project_field":
        (_, d), = wbk.find("Projects", id=rid)
        return {"restore": [["Projects", {"id": rid}, {k: d.get(k) for k in wbk.hdr("Projects")}]]}
    if op == "add_update":
        return {"delete": [["Updates", {"id": rid, "grade": f.get("grade"), "update": f.get("update")}]]}
    if op == "add_design_milestone":
        return {"delete": [["Design milestones", {"design_id": rid, "level": int(f.get("level") or 0)}]]}
    if op == "add_design_review":
        return {"delete": [["Design reviews", {"design_id": rid, "country": f.get("country")}]]}
    if op == "set_design_review":
        rows = wbk.find("Design reviews", design_id=rid, country=f.get("country"))
        return {"restore": [["Design reviews", {"design_id": rid, "country": f.get("country")}, d] for _, d in rows]}
    if op == "set_policy":
        rows = wbk.find("Policy", country=rid, topic=f.get("topic")) if "Policy" in wbk.wb.sheetnames else []
        if rows:
            return {"restore": [["Policy", {"country": rid, "topic": f.get("topic")}, rows[0][1]]]}
        return {"delete": [["Policy", {"country": rid, "topic": f.get("topic")}]]}
    if op == "new_project":
        return {"delete": [[s, {"id": rid}] for s in ("Projects", "Milestones", "Updates")]
                + [["Coverage check", {"tracker_record": rid}]]}
    if op == "new_design":
        return {"delete": [["Designs", {"design_id": rid}], ["Design milestones", {"design_id": rid}],
                           ["Design reviews", {"design_id": rid}], ["Coverage check", {"tracker_record": rid}]]}
    return {}


def add(wbk, run_id, today, rid, op, summary, flag, sid, spec, item_url):
    ensure(wbk)
    nos = [int(d["check_no"]) for _, d in wbk.rows(SHEET) if str(d.get("check_no") or "").isdigit()]
    no = max(nos, default=0) + 1
    spec = dict(spec, source_id=sid, url=item_url)
    wbk.append(SHEET, check_no=no, flagged_on=str(today), run_id=run_id, record_id=rid, op=op, summary=summary,
               why=why(flag), source_id=sid, status="Open", undo=json.dumps(spec, ensure_ascii=False, default=str))
    return no


def open_checks(wbk):
    if SHEET not in wbk.wb.sheetnames:
        return []
    return [d for _, d in wbk.rows(SHEET) if d.get("status") == "Open"]


def _match(d, m, sid=None):
    ok = all(str(d.get(k)) == str(v) for k, v in m.items() if v not in (None, ""))
    # Rows a change added carry its source; match on it too, so an older row with the same keys survives.
    return ok and (sid is None or "source_id" not in d or d.get("source_id") in (None, "", sid))


def undo(wbk, check, today):
    """Reverse one check's change. Returns a list of plain-language lines describing what was done."""
    spec, done = json.loads(check["undo"] or "{}"), []
    sid = spec.get("source_id")
    for sheet, m in spec.get("delete", []):
        if sheet not in wbk.wb.sheetnames:
            continue
        ws = wbk.wb[sheet]
        # rows added by the change itself carry its source id; Coverage check rows carry it as primary_source_id
        whole = check["op"] in ("new_project", "new_design") or sheet in ("Projects", "Designs", "Coverage check")
        rows = [r for r, d in wbk.rows(sheet) if _match(d, m, None if whole else sid)]
        for r in sorted(rows, key=lambda r: -r[0].row):
            ws.delete_rows(r[0].row, 1)
        if rows:
            done.append(f"removed {len(rows)} row(s) from {sheet}")
    for sheet, m, old in spec.get("restore", []):
        h = wbk.hdr(sheet)
        for r, d in wbk.rows(sheet):
            if _match(d, m):
                for k, v in old.items():
                    if k in h:
                        r[h.index(k)].value = v
                done.append(f"restored the earlier values in {sheet}")
                break
    for sheet, d in spec.get("insert", []):
        wbk.append(sheet, **d)
        done.append(f"put back a row in {sheet}")
    wbk.append("Change log", run_id=f"reply {today}", changed_at=str(today), sheet=SHEET, record_id=check["record_id"],
               field=f"undo check {check['check_no']}", old_value=check.get("summary"), new_value="undone: " + "; ".join(done),
               rule="Reviewer replied that the change is wrong", source_id=sid, supporting_quote="", flag="")
    remember_rejected(check["record_id"], check["op"], spec.get("url"))
    return done


def resolve(wbk, no, status, note, today):
    for r, d in wbk.rows(SHEET):
        if str(d.get("check_no")) == str(no):
            h = wbk.hdr(SHEET)
            r[h.index("status")].value = status
            r[h.index("resolved_on")].value = str(today)
            r[h.index("resolution")].value = note
            return True
    return False


def load_rejected():
    try:
        with open(REJECTED, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def remember_rejected(rid, op, url):
    xs = load_rejected()
    xs.append({"record_id": rid, "op": op, "url": url})
    os.makedirs(os.path.dirname(REJECTED), exist_ok=True)
    with open(REJECTED, "w", encoding="utf-8") as f:
        json.dump(xs, f, indent=1, ensure_ascii=False)


def was_rejected(rid, op, url):
    u = (url or "").rstrip("/")
    return any(x["record_id"] == rid and x["op"] == op and (x.get("url") or "").rstrip("/") == u for x in load_rejected())
