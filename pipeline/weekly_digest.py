"""Weekly digest email (docs/PIPELINE.md, "Audit trail and reverting").

Summarises the last seven daily runs (runs/*.json) for a person who has two minutes on a Monday:
  1. the week in numbers
  2. what needs a check (design approvals, licences, setbacks, new records)
  3. every change, grouped by country, in plain words with its source
  4. what was held back and why, and any source that failed
Sends an HTML email with a plain-text copy by SMTP when the secrets are set; otherwise writes
runs/digest_preview.html and prints the text.
"""
import datetime as dt
import glob
import html
import json
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_keys import MILESTONE_LABEL  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DASHBOARD = "https://eaguilar-git.github.io/european-smr-tracker/"
LEVEL = {1: "R&D", 2: "Pre-licensing", 3: "Design approved", 4: "Reference plant committed or building", 5: "Operating"}
FIELD = {"site": "Site", "design_id": "Design", "units": "Units", "total_mwe": "Total capacity (MWe)",
         "units_note": "Units note", "target_operation_stated": "Stated target for operation",
         "financing_level": "Financing level", "financing_note": "Financing", "status": "Status",
         "vendor_commitment": "Vendor commitment", "next_milestone": "Next milestone",
         "developer_or_owner": "Developer", "offtaker": "Offtaker", "end_use": "End use", "notes": "Notes"}
NAVY, INK, MUTED, LINE, AMBER = "#00226A", "#1B2133", "#5B6276", "#E3E6EE", "#B7791F"
ROUTINE_FLAG = "rests on trade press only"


def names():
    """Record id -> (name, country) from the workbook, so the email speaks in names, not codes."""
    from openpyxl import load_workbook
    from vocab import XLSX
    wb = load_workbook(XLSX, read_only=True)
    out = {}
    it = wb["Projects"].iter_rows(values_only=True)
    h = next(it)
    for r in it:
        d = dict(zip(h, r))
        out[d["id"]] = (d.get("project") or d["id"], d.get("country") or "Other")
    it = wb["Designs"].iter_rows(values_only=True)
    h = next(it)
    for r in it:
        d = dict(zip(h, r))
        out[d["design_id"]] = (f"{d.get('design') or d['design_id']} (design)", "Designs")
    return out


def say(c):
    """One change in plain words."""
    f, op = c["fields"], c["op"]
    if op == "add_milestone":
        return f"{MILESTONE_LABEL.get(f.get('key'), f.get('key'))} ({f.get('date') or 'undated'}). {f.get('note') or ''}".strip()
    if op == "remove_milestone":
        return f"Removed: {MILESTONE_LABEL.get(f.get('key'), f.get('key'))}. {f.get('note') or ''}".strip()
    if op == "set_project_field":
        return "; ".join(f"{FIELD.get(k, k)} set to {v}" for k, v in f.items())
    if op == "add_update":
        return f"{f.get('grade')}: {f.get('update')}"
    if op == "add_design_milestone":
        lvl = int(f.get("level", 0))
        return f"Reached level {lvl}, {LEVEL.get(lvl, '')} ({f.get('date')}). {f.get('note') or ''}".strip()
    if op in ("add_design_review", "set_design_review"):
        return f"{f.get('country')} regulator review: step {f.get('step_no')} {str(f.get('status', '')).lower()} ({f.get('date')})"
    if op == "new_project":
        return f"New record: {f.get('project')}, {f.get('developer_or_owner')}, site {f.get('site') or 'not named'}"
    if op == "new_design":
        return f"New design: {f.get('design')} ({f.get('vendor')})"
    return op


def collect(today, days):
    since = today - dt.timedelta(days=days)
    runs = []
    def _order(p):  # 2026-12-12.json is the day's first run, then -2, -3 ...
        b = os.path.basename(p)[:-5]
        return (b[:10], int(b[11:] or 1) if b[11:].isdigit() or not b[11:] else 0)
    for p in sorted(glob.glob(os.path.join(ROOT, "runs", "*.json")), key=_order):
        try:
            d = dt.date.fromisoformat(os.path.basename(p)[:10])
        except ValueError:
            continue
        if since < d <= today:
            with open(p, encoding="utf-8") as f:
                runs.append(json.load(f))
    written = [c for r in runs for c in r.get("written", [])]
    done = {c["record_id"] for c in written}
    held = [c for r in runs for c in r.get("held", []) if c["record_id"] not in done]  # record later written: resolved
    fails = {}  # only sources still failing in the latest run; earlier failures since fixed are not news
    for h in (runs[-1].get("health", []) if runs else []):
        if not h["ok"]:
            fails[h["source"]] = h["detail"]
    items = sum(len(r.get("items", [])) for r in runs)
    passed = sum(1 for r in runs for i in r.get("items", []) if i.get("screen", {}).get("decision") == "pass")
    usage = [r.get("usage") or {} for r in runs]
    cost = sum(u.get("input", 0) * 4e-6 + u.get("output", 0) * 20e-6 + u.get("cache_read", 0) * 0.2e-6 for u in usage)
    return dict(runs=len(runs), items=items, passed=passed, written=written, held=held, fails=fails, cost=cost)


def build(today=None, days=7, nm=None):
    today = today or dt.date.today()
    nm = nm if nm is not None else names()
    D = collect(today, days)
    W = D["written"]
    check = [c for c in W if c.get("flag") and c["flag"] != ROUTINE_FLAG]
    records = {c["record_id"] for c in W}
    nm_of = lambda rid: nm.get(rid, (rid, "Other"))  # noqa: E731
    by_place = {}
    for c in W:
        by_place.setdefault(nm_of(c["record_id"])[1], {}).setdefault(c["record_id"], []).append(c)
    subject = (f"SMR tracker weekly: {len(records)} records changed"
               + (f", {len(check)} to check" if check else "") + f" (week to {today:%d %b})")
    repo = os.environ.get("REPO_URL", "https://github.com/eaguilar-git/european-smr-tracker")
    flag_text = lambda c: "; ".join(x for x in (c.get("flag") or "").split("; ") if x != ROUTINE_FLAG)  # noqa: E731

    # ---- plain text ----
    T = [subject, "", f"{D['runs']} daily runs. {D['items']} news items collected, {D['passed']} read by Claude. "
         f"{len(W)} changes to {len(records)} records, {len(D['held'])} held back. Model cost about ${D['cost']:.2f}.", ""]
    if check:
        T.append("NEEDS A CHECK")
        T += [f"- {nm_of(c['record_id'])[0]}: {say(c)} [{flag_text(c)}] {c['item']}" for c in check]
        T.append("")
    for place in sorted(by_place, key=lambda p: (p == "Designs", p)):
        T.append(place.upper())
        for rid, cs in by_place[place].items():
            T.append(f"  {nm_of(rid)[0]}")
            T += [f"  - {say(c)} {c['item']}" for c in cs]
        T.append("")
    if D["held"]:
        T.append("HELD BACK (not written)")
        T += [f"- {nm_of(c['record_id'])[0]}: {c['outcome'][6:]} {c['item']}" for c in D["held"]]
        T.append("")
    if D["fails"]:
        T += ["SOURCES THAT FAILED: " + ", ".join(D["fails"]), ""]
    T += [f"Dashboard: {DASHBOARD}", f"Every change with its quote: Change log sheet, {repo}/blob/main/SMR_Pipeline_Tracker_data.xlsx",
          f"Daily logs: {repo}/tree/main/runs"]
    text = "\n".join(T)

    # ---- HTML (inline styles: email clients ignore style sheets) ----
    e = html.escape
    a = lambda url, label="source": f'<a href="{e(url)}" style="color:{NAVY}">{e(label)}</a>'  # noqa: E731
    kpi = lambda n, label: (f'<td style="padding:14px 16px;border:1px solid {LINE};border-radius:8px;width:33%">'  # noqa: E731
                            f'<div style="font-size:26px;font-weight:700;color:{NAVY}">{n}</div>'
                            f'<div style="font-size:13px;color:{MUTED}">{label}</div></td>')
    h2 = lambda t: f'<h2 style="font-size:16px;color:{NAVY};margin:28px 0 8px">{t}</h2>'  # noqa: E731
    H = [f'<div style="font-family:Arial,Helvetica,sans-serif;color:{INK};max-width:640px;margin:0 auto;font-size:14px;line-height:1.5">',
         f'<div style="background:{NAVY};color:#fff;padding:20px 24px;border-radius:8px 8px 0 0">'
         f'<div style="font-size:12px;letter-spacing:.08em;text-transform:uppercase;opacity:.8">European SMR Pipeline Tracker</div>'
         f'<div style="font-size:20px;font-weight:700;margin-top:4px">Week to {today:%d %B %Y}</div></div>',
         '<div style="padding:20px 24px;border:1px solid #E3E6EE;border-top:0;border-radius:0 0 8px 8px">',
         f'<table role="presentation" style="width:100%;border-collapse:separate;border-spacing:8px 0;margin:0 -8px"><tr>'
         f'{kpi(len(records), "records changed")}{kpi(len(check), "need a check")}{kpi(len(D["held"]), "held back")}</tr></table>',
         f'<p style="color:{MUTED};font-size:13px;margin:12px 0 0">{D["runs"]} daily runs read {D["items"]} news items; '
         f'{D["passed"]} passed the relevance filter and were read by Claude. Model cost about ${D["cost"]:.2f}.</p>']
    if check:
        H.append(h2("Needs a check"))
        H.append(f'<p style="margin:0 0 8px;color:{MUTED};font-size:13px">Already written to the dashboard. These move a design '
                 'or project a long way, or add a record, so a second look is worth it.</p>')
        for c in check:
            H.append(f'<div style="border-left:3px solid {AMBER};padding:6px 12px;margin:8px 0;background:#FFF8EC">'
                     f'<strong>{e(nm_of(c["record_id"])[0])}</strong> · {e(say(c))} '
                     f'<span style="color:{MUTED};font-size:12px">({e(flag_text(c))})</span> {a(c["item"])}</div>')
    if W:
        H.append(h2("What changed"))
        for place in sorted(by_place, key=lambda p: (p == "Designs", p)):
            H.append(f'<div style="font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:{MUTED};'
                     f'margin:18px 0 4px;border-bottom:1px solid {LINE};padding-bottom:4px">{e(place)}</div>')
            for rid, cs in by_place[place].items():
                H.append(f'<div style="margin:8px 0 2px;font-weight:700">{e(nm_of(rid)[0])}</div><ul style="margin:0;padding-left:18px">')
                H += [f'<li style="margin:2px 0">{e(say(c))} {a(c["item"])}</li>' for c in cs]
                H.append('</ul>')
    else:
        H.append(f'<p style="margin-top:20px">No changes this week.</p>')
    if D["held"]:
        H.append(h2("Held back"))
        H.append(f'<p style="margin:0 0 8px;color:{MUTED};font-size:13px">Proposed by Claude but stopped by a check, so not on the dashboard.</p><ul style="margin:0;padding-left:18px">')
        H += [f'<li>{e(nm_of(c["record_id"])[0])}: {e(c["outcome"][6:])} {a(c["item"])}</li>' for c in D["held"]]
        H.append('</ul>')
    if D["fails"]:
        H.append(h2("Sources that failed"))
        H.append('<ul style="margin:0;padding-left:18px">' + "".join(f'<li>{e(k)}: {e(v)}</li>' for k, v in D["fails"].items()) + '</ul>')
    H.append(f'<p style="margin:28px 0 0"><a href="{DASHBOARD}" style="display:inline-block;background:{NAVY};color:#fff;'
             f'padding:10px 16px;border-radius:6px;text-decoration:none;font-weight:700">Open the dashboard</a></p>'
             f'<p style="color:{MUTED};font-size:12px;margin-top:16px">Every change, with the quote it rests on, is in the '
             f'{a(repo + "/blob/main/SMR_Pipeline_Tracker_data.xlsx", "Change log sheet")}. Daily logs: {a(repo + "/tree/main/runs", "runs folder")}.</p>'
             '</div></div>')
    return subject, text, "".join(H)


def main():
    subject, text, body = build()
    need = ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "DIGEST_TO"]
    if not all(os.environ.get(k) for k in need):
        with open(os.path.join(ROOT, "runs", "digest_preview.html"), "w", encoding="utf-8") as f:
            f.write(body)
        print("Email secrets not set; preview written to runs/digest_preview.html\n")
        print(text)
        return
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"SMR tracker <{os.environ['SMTP_USER']}>"
    msg["To"] = os.environ["DIGEST_TO"]
    msg.set_content(text)
    msg.add_alternative(body, subtype="html")
    port = int(os.environ["SMTP_PORT"])
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], port, context=ctx) as s:
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(os.environ["SMTP_HOST"], port) as s:
            s.starttls(context=ctx)
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            s.send_message(msg)
    print("Digest sent.")


if __name__ == "__main__":
    main()
