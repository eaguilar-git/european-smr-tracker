"""Weekly digest email (docs/PIPELINE.md, "Audit trail and reverting").

Summarises the last seven runs in runs/*.json: what was written (by country), what was held and why,
what was flagged for extra care, and sources that failed. Sends it by SMTP when the secrets are set;
otherwise prints it.
"""
import datetime as dt
import glob
import json
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def build(today=None, days=7):
    today = today or dt.date.today()
    since = today - dt.timedelta(days=days)
    runs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "runs", "*.json"))):
        d = dt.date.fromisoformat(os.path.basename(p)[:10])
        if since < d <= today:
            with open(p, encoding="utf-8") as f:
                runs.append(json.load(f))
    written = [c for r in runs for c in r.get("written", [])]
    held = [c for r in runs for c in r.get("held", [])]
    flagged = [c for r in runs for c in r.get("flagged", [])]
    failed = sorted({h["source"] for r in runs for h in r.get("health", []) if not h["ok"]})
    items = sum(len(r.get("items", [])) for r in runs)
    passed = sum(1 for r in runs for i in r.get("items", []) if i.get("screen", {}).get("decision") == "pass")
    repo = os.environ.get("REPO_URL", "")
    L = [f"European SMR Pipeline Tracker: week to {today:%d %b %Y}", "",
         f"{len(runs)} daily runs. {items} news items read, {passed} passed the relevance filter.",
         f"{len(written)} changes written, {len(flagged)} flagged for extra care, {len(held)} held.", ""]
    if written:
        L.append("Changes written")
        for c in written:
            det = "; ".join(f"{k}: {v}" for k, v in c["fields"].items())[:200]
            L.append(f"- {c['record_id']} ({c['op']}): {det}  <{c['item']}>")
        L.append("")
    if flagged:
        L.append("Flagged for extra care (written; please check)")
        L += [f"- {c['record_id']} ({c['op']}): {c.get('flag')}  <{c['item']}>" for c in flagged]
        L.append("")
    if held:
        L.append("Held (not written)")
        L += [f"- {c['record_id']} ({c['op']}): {c['outcome'][6:]}  <{c['item']}>" for c in held]
        L.append("")
    if failed:
        L += ["Sources that failed at least once: " + ", ".join(failed), ""]
    if repo:
        L += [f"Daily logs: {repo}/tree/main/runs", f"Every change: Change log sheet in {repo}/blob/main/SMR_Pipeline_Tracker_data.xlsx"]
    return "\n".join(L)


def main():
    body = build()
    need = ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "DIGEST_TO"]
    if not all(os.environ.get(k) for k in need):
        print("Email secrets not set; digest below.\n")
        print(body)
        return
    msg = EmailMessage()
    msg["Subject"] = body.splitlines()[0]
    msg["From"] = os.environ["SMTP_USER"]
    msg["To"] = os.environ["DIGEST_TO"]
    msg.set_content(body)
    port = int(os.environ["SMTP_PORT"])
    if port == 465:
        with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], port, context=ssl.create_default_context()) as s:
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(os.environ["SMTP_HOST"], port) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            s.send_message(msg)
    print("Digest sent.")


if __name__ == "__main__":
    main()
