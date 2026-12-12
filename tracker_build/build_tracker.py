"""Rebuild SMR_Pipeline_Tracker.html from SMR_Pipeline_Tracker_data.xlsx.

Usage (from the SMR_Pipeline_Tracker folder):
    python3 tracker_build/build_tracker.py

Edit only the blue cells in the workbook (Projects, Milestones, Updates, Designs,
Design milestones, Sources, and "As of" in Read me). Record type, stage, evidence
status, momentum and design maturity are recomputed here by rule and written back
to the workbook, so the workbook and the page always agree.
Requires: openpyxl (pip install openpyxl).
"""
import datetime, json, os, sys
from openpyxl import load_workbook

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
XLSX = os.path.join(ROOT, "SMR_Pipeline_Tracker_data.xlsx")
OUT = os.path.join(ROOT, "SMR_Pipeline_Tracker.html")

STAGES = ["Interest", "Defined", "Development", "Licensed to build", "Committed", "Construction", "Operating"]
STAGE_DEF = {
    "Interest": "Agreement or study with no developer at a specific site (a signal, not a project)",
    "Defined": "Named developer and a specific site or site shortlist",
    "Development": "Site, planning, environmental or licence application filed, or binding project agreement signed",
    "Licensed to build": "The project holds a construction licence or permit for its site",
    "Committed": "Unconditional final investment decision",
    "Construction": "First nuclear concrete poured",
    "Operating": "Connected to the grid",
}
MILESTONES = [
    ("dev", "Developer or owner named"),
    ("site", "Specific site or site shortlist named"),
    ("design", "Reactor design selected"),
    ("approvals", "Site, planning or environmental approval step filed for this project"),
    ("lic_filed", "Nuclear site or construction licence applied for, for this project"),
    ("contract", "Binding project agreement signed (early works, FEED, JDA, JV, land)"),
    ("permit_granted", "Construction licence granted for this project"),
    ("fid", "Unconditional final investment decision"),
    ("concrete", "First nuclear concrete"),
    ("operation", "Grid connection"),
]
MATURITY = [
    (1, "R&D", "Design work funded; lab or test work"),
    (2, "Pre-licensing", "A regulator design review under way"),
    (3, "Design approved", "A regulator in any country has approved the reactor design, through design certification or within a licence to build it"),
    (4, "Reference plant committed or building", "Investment decision or construction for a first unit anywhere"),
    (5, "Reference plant operating", "First unit connected to the grid"),
]
FIN_LEVELS = ["None disclosed", "Development funding", "Public support applied for or signalled",
              "Public support or debt committed", "Financial close"]
GRADES = ["Binding", "Formal step", "Intent", "Setback"]
UNVERIFIED = {"TRK", "TRK_KD"}


ORDER_TIERS = ["Not counted", "Signal naming the design", "Design selected", "Vendor agreement", "Vendor contract, before investment decision", "Firm order: vendor contract and investment decision"]

def s(v):
    return "" if v is None else str(v).strip()


def d(x):
    if not x:
        return None
    p = str(x).split("-")
    return datetime.date(int(p[0]), int(p[1]) if len(p) > 1 else 6, int(p[2]) if len(p) > 2 else 15)


def table(ws):
    rows = list(ws.iter_rows(values_only=True))
    hdr = [s(h) for h in rows[0]]
    return hdr, [dict(zip(hdr, r)) for r in rows[1:] if any(c is not None for c in r)]


def stage_of(m):
    if "operation" in m: return "Operating"
    if "concrete" in m: return "Construction"
    if "fid" in m: return "Committed"
    if "permit_granted" in m: return "Licensed to build"
    if "dev" in m and "site" in m and ("approvals" in m or "lic_filed" in m or "contract" in m): return "Development"
    if "dev" in m and "site" in m: return "Defined"
    return "Interest"


def num(v):
    try:
        return None if v in (None, "") else float(v)
    except ValueError:
        return None


def main():
    wb = load_workbook(XLSX)
    readme = {s(r[0]): s(r[1]) for r in wb["Read me"].iter_rows(values_only=True) if r[0]}
    as_of = readme.get("As of") or datetime.date.today().isoformat()
    asof = d(as_of)
    _, projs = table(wb["Projects"]); _, mils = table(wb["Milestones"]); _, ups = table(wb["Updates"])
    _, des = table(wb["Designs"]); _, dms = table(wb["Design milestones"]); _, srcs = table(wb["Sources"])
    _, drv = table(wb["Design reviews"]) if "Design reviews" in wb.sheetnames else (None, [])
    _, apr = table(wb["Approval processes"]) if "Approval processes" in wb.sheetnames else (None, [])
    approval = {}
    for r in apr:
        c = s(r["country"]); n = int(num(r["step_no"]) or 0); a = approval.setdefault(c, {"route": "", "src": "", "steps": []})
        if n == 0:
            a["route"] = s(r["what_it_means"]); a["src"] = s(r["source_id"])
        else:
            a["steps"].append({"n": n, "t": s(r["step"]), "m": s(r["what_it_means"]), "ok": s(r["approves_design"]) == "Yes", "src": s(r["source_id"])})
    for a in approval.values():
        a["steps"].sort(key=lambda x: x["n"])
    _, pol = table(wb["Policy"]) if "Policy" in wb.sheetnames else (None, [])
    policy = {}
    for r in pol:
        policy.setdefault(s(r["country"]), []).append({"topic": s(r["topic"]), "status": s(r["status"]), "lv": int(num(r["strength"]) or 0),
                                                       "detail": s(r["detail"]), "date": s(r["date"]), "src": s(r["source_id"])})

    mil_by = {}
    for m in mils:
        if s(m["met"]).lower() == "yes":
            mil_by.setdefault(s(m["id"]), {})[s(m["milestone_key"])] = {"date": s(m["date"]), "src": s(m["source_id"]), "note": s(m["note"])}
    up_by = {}
    for u in ups:
        if s(u["grade"]) not in GRADES:
            sys.exit(f"Unknown grade '{u['grade']}' for {u['id']}: use one of {GRADES}")
        up_by.setdefault((s(u["linked_type"]) or "Project", s(u["id"])), []).append(
            {"date": s(u["date"]), "grade": s(u["grade"]), "text": s(u["update"]), "src": s(u["source_id"])})
    def sort_ups(lst): return sorted(lst, key=lambda x: d(x["date"]) or datetime.date(1900, 1, 1), reverse=True)

    designs = []
    for x in des:
        did = s(x["design_id"])
        ms = sorted([{"level": int(m["level"]), "date": s(m["date"]), "note": s(m["note"]), "src": s(m["source_id"])}
                     for m in dms if s(m["design_id"]) == did and s(m["met"]).lower() == "yes"], key=lambda m: m["level"])
        lvl = max([m["level"] for m in ms if m["src"] not in UNVERIFIED], default=0)
        designs.append({"id": did, "name": s(x["design"]), "vendor": s(x["vendor"]), "tech": s(x["technology"]), "app": s(x["application"]),
                        "mwe_unit": num(x["mwe_per_unit"]), "catalog_id": s(x["catalog_id"]), "note": s(x["note"]),
                        "level": lvl, "level_label": MATURITY[lvl - 1][1] if lvl else "Not assessed", "ms": ms,
                        "reviews": [{"country": s(r["country"]), "reg": s(r["regulator"]), "step": int(num(r["step_no"])) if num(r["step_no"]) else 0, "status": s(r["status"]), "date": s(r["date"]), "note": s(r["note"]), "src": s(r["source_id"])} for r in drv if s(r["design_id"]) == did],
                        "updates": sort_ups(up_by.get(("Design", did), []))})
    dmap = {x["id"]: x for x in designs}

    out = []
    for p in projs:
        pid = s(p["id"]); m = mil_by.get(pid, {})
        msrc = {k: v for k, v in m.items() if v["src"] not in UNVERIFIED}
        st, st_s = stage_of(m), stage_of(msrc)
        n_unv = len(m) - len(msrc)
        evidence = "Sourced" if m and not n_unv else ("Unverified" if m and not msrc else ("Partly sourced" if m else "No evidence"))
        u_all = sort_ups(up_by.get(("Project", pid), []))
        dated = [u for u in u_all if u["date"]]
        if s(p["status"]).lower() == "withdrawn": mo = "Withdrawn"
        elif not dated: mo = "No dated evidence"
        elif dated[0]["grade"] == "Setback" and (asof - d(dated[0]["date"])).days <= 365: mo = "Setback"
        else:
            real = [u for u in dated if u["grade"] in ("Binding", "Formal step")]
            if not real: mo = "Intent only"
            else:
                age = (asof - d(real[0]["date"])).days
                mo = "Active" if age <= 365 else ("Slowing" if age <= 730 else "Stalled")
        dz = dmap.get(s(p["design_id"]), {"name": s(p["design_as_reported"]), "tech": "", "level": 0, "level_label": "Not assessed"})
        fin = int(p["financing_level"] or 0)
        rec = {
            "id": pid, "country": s(p["country"]), "name": s(p["project"]), "developer": s(p["developer_or_owner"]),
            "design_id": s(p["design_id"]), "design": dz["name"], "design_reported": s(p["design_as_reported"]), "tech": dz.get("tech", ""),
            "ptype": s(p["project_type"]) or "Commercial", "site": s(p["site"]), "lat": float(p["lat"]), "lon": float(p["lon"]),
            "units": num(p["units"]), "mwe": num(p["total_mwe"]), "units_note": s(p["units_note"]), "end_use": s(p["end_use"]),
            "offtaker": s(p["offtaker"]), "offtaker_src": s(p["offtaker_source"]), "target": s(p["target_operation_stated"]), "target_src": s(p["target_source"]),
            "fin": fin, "fin_label": FIN_LEVELS[fin], "fin_note": s(p["financing_note"]), "fin_src": s(p["financing_source"]),
            "status": s(p["status"]) or "Active", "origin": s(p["origin"]), "flag": s(p["notes"]), "watch": s(p["next_milestone"]),
            "milestones": {k: dict(m[k], met=True) if k in m else {"met": False, "date": "", "src": "", "note": ""} for k, _ in MILESTONES},
            "stage": st, "stage_s": st_s, "evidence": evidence, "momentum": mo, "updates": u_all,
            "last_update": u_all[0]["date"] if u_all else "",
        }
        # order book tier: 0 none, 1 signal, 2 design selected, 3 vendor agreement, 4 vendor contract before FID, 5 firm order
        vc = s(p.get("vendor_commitment"))
        if vc and vc not in ("Contract", "Agreement"):
            sys.exit(f"Unknown vendor_commitment '{vc}' for {pid}: use Contract, Agreement or leave blank")
        def tier(stage, src_ok):
            if rec["ptype"] == "Demonstrator" or rec["status"] == "Withdrawn" or rec["design_id"] in ("", "none"): return 0
            if stage == "Interest": return 1
            if vc and "contract" in m and (src_ok or m["contract"]["src"] not in UNVERIFIED):
                if vc == "Agreement": return 3
                return 5 if "fid" in m and (src_ok or m["fid"]["src"] not in UNVERIFIED) else 4
            return 2
        rec["order"], rec["order_s"] = tier(st, True), tier(st_s, False)
        out.append(rec)

    # write computed columns back
    ws = wb["Projects"]; hdr = [s(c.value) for c in ws[1]]; col = {h: i + 1 for i, h in enumerate(hdr)}
    for r_i, rec in enumerate(out, start=2):
        for h, v in [("record_type", "Signal" if rec["stage"] == "Interest" else "Project"), ("stage", rec["stage"]),
                     ("stage_sourced_only", rec["stage_s"]), ("evidence_status", rec["evidence"]), ("momentum", rec["momentum"]),
                     ("design_maturity", dmap[rec["design_id"]]["level_label"] if rec["design_id"] in dmap else "")]:
            ws.cell(row=r_i, column=col[h], value=v)
    wd = wb["Designs"]; hd = [s(c.value) for c in wd[1]]; cd = {h: i + 1 for i, h in enumerate(hd)}
    for r_i, x in enumerate(designs, start=2):
        wd.cell(row=r_i, column=cd["maturity_level"], value=x["level"]); wd.cell(row=r_i, column=cd["maturity_label"], value=x["level_label"])
    wb.save(XLSX)

    sources = {s(r["source_id"]): {"org": s(r["organisation"]), "title": s(r["title"]), "url": s(r["url"]), "date": s(r["document_date"])} for r in srcs if r["source_id"]}
    meta = {"as_of": as_of, "stages": STAGES, "stage_def": STAGE_DEF, "milestones": MILESTONES, "fin_levels": FIN_LEVELS,
            "grades": GRADES, "order_tiers": ORDER_TIERS, "maturity": MATURITY, "approval": approval, "policy": policy, "unverified": sorted(UNVERIFIED), "sources": sources}
    tpl = open(os.path.join(HERE, "template.html"), encoding="utf-8").read()
    atlas = open(os.path.join(HERE, "countries-50m.json"), encoding="utf-8").read()
    data = json.dumps({"meta": meta, "projects": out, "designs": designs}, ensure_ascii=False).replace("</", "<\\/")
    open(OUT, "w", encoding="utf-8").write(tpl.replace("__DATA__", data).replace("__ATLAS__", atlas))
    n_proj = sum(1 for r in out if r["stage"] != "Interest")
    print(f"Built {OUT}: {n_proj} projects, {len(out) - n_proj} signals, {len(designs)} designs, as of {as_of}")


if __name__ == "__main__":
    main()
