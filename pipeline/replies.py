"""Read the manager's email replies to the weekly digest and clear or undo checks.

The manager's digest lists open checks by number. A reply such as

    ok 1 3
    wrong 2

confirms checks 1 and 3 and undoes check 2 (pipeline/checks.py). "ok all" confirms every check in that
email. Only the first lines of the reply are read, down to the quoted original.

Safeguards: a reply is used only if it comes from the DIGEST_TO address AND its subject still carries
the reference code of a digest sent in the last 21 days (a code made from the mail password, so
nobody else can make one). Each reply is used once (pipeline/state/replies.json).

Usage
  python pipeline/replies.py            read new replies, apply them to the workbook, note what was done
  python pipeline/replies.py --ack      email the manager a short note of what was done (after a good build)
Needs SMTP_USER, SMTP_PASSWORD, DIGEST_TO (IMAP_HOST defaults to imap.gmail.com). Without them it does nothing.
"""
import datetime as dt
import email
import email.utils
import hashlib
import hmac
import imaplib
import json
import os
import re
import sys
from email.header import decode_header, make_header

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "pipeline", "state", "replies.json")
LAST = os.path.join(ROOT, "pipeline", "state", "replies_last.json")
OK = r"(?:ok|okay|confirm(?:ed)?|correct|right|fine|yes)"
BAD = r"(?:wrong|undo|incorrect|reject(?:ed)?|remove|no)"


def ref_code(day, secret=None):
    """Reference code for the digest sent on `day`; put in the subject as [ref XXXXXX]."""
    secret = secret or os.environ.get("SMTP_PASSWORD", "")
    return hmac.new(secret.encode(), str(day).encode(), hashlib.sha256).hexdigest()[:6].upper()


def valid_ref(subject, today, secret=None, days=21):
    m = re.search(r"\[ref ([0-9A-F]{6})\]", subject or "")
    if not m:
        return None
    for k in range(days + 1):
        d = today - dt.timedelta(days=k)
        if hmac.compare_digest(m.group(1), ref_code(d, secret)):
            return d
    return None


def reply_text(msg):
    """The new part of a reply: text before the quoted original."""
    body = ""
    for part in (msg.walk() if msg.is_multipart() else [msg]):
        if part.get_content_type() == "text/plain" and not part.get_filename():
            body = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
            break
    out = []
    for line in body.splitlines():
        if line.startswith(">") or re.match(r"^\s*On .+wrote:\s*$", line) or line.strip().startswith("-----Original"):
            break
        out.append(line)
    return "\n".join(out)


def parse(text):
    """Return ({'ok': set, 'bad': set}, all_ok) from reply text."""
    t = text.lower().replace(",", " ").replace(" and ", " ").replace("#", " ")
    res = {"ok": set(), "bad": set()}
    all_ok = bool(re.search(rf"\b{OK}\s+all\b|\ball\s+{OK}\b", t))
    for key, word in (("ok", OK), ("bad", BAD)):
        for m in re.finditer(rf"\b{word}\b((?:\s+\d+)+)", t):
            res[key] |= {int(x) for x in m.group(1).split()}
    res["ok"] -= res["bad"]  # if both, undo wins
    return res, all_ok


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)


def apply_reply(wbk, text, today, listed=None):
    """Apply one reply. `listed` = check numbers that email showed (for 'ok all'). Returns lines for the note."""
    res, all_ok = parse(text)
    open_ = {int(d["check_no"]): d for d in checks.open_checks(wbk)}
    if all_ok:
        res["ok"] |= {n for n in (listed or open_) if n not in res["bad"]}
    lines = []
    for n in sorted(res["bad"]):
        if n in open_:
            done = checks.undo(wbk, open_[n], today)
            checks.resolve(wbk, n, "Undone", "Reviewer: wrong. " + "; ".join(done), today)
            lines.append(f"Check {n} undone ({open_[n]['summary'][:90]}).")
        else:
            lines.append(f"Check {n} was not open, so nothing was changed.")
    for n in sorted(res["ok"]):
        if n in open_:
            checks.resolve(wbk, n, "Confirmed", "Reviewer: ok", today)
            lines.append(f"Check {n} confirmed.")
        else:
            lines.append(f"Check {n} was not open, so nothing was changed.")
    return lines


def fetch(today):
    user, pw, boss = (os.environ.get(k) for k in ("SMTP_USER", "SMTP_PASSWORD", "DIGEST_TO"))
    if not (user and pw and boss):
        print("Mail secrets not set; no replies read.")
        return []
    boss = boss.split(",")[0].strip().lower()
    seen = set(_load(STATE, []))
    out = []
    with imaplib.IMAP4_SSL(os.environ.get("IMAP_HOST", "imap.gmail.com")) as M:
        M.login(user, pw)
        M.select("INBOX", readonly=True)
        since = (today - dt.timedelta(days=21)).strftime("%d-%b-%Y")
        _, data = M.search(None, f'(SINCE {since} SUBJECT "SMR tracker")')
        for num in (data[0] or b"").split():
            _, msg_data = M.fetch(num, "(RFC822)")
            msg = email.message_from_bytes(msg_data[0][1])
            mid = msg.get("Message-ID", "")
            sender = email.utils.parseaddr(msg.get("From", ""))[1].lower()
            subject = str(make_header(decode_header(msg.get("Subject", ""))))
            if mid in seen or sender != boss or not subject.lower().startswith("re:"):
                continue
            if not valid_ref(subject, today, pw):
                continue
            out.append({"id": mid, "subject": subject, "text": reply_text(msg)})
    return out


def main(today=None):
    from apply import Workbook
    today = today or dt.date.today()
    replies = fetch(today)
    if not replies:
        _save(LAST, [])
        return
    wbk = Workbook()
    seen, notes = _load(STATE, []), []
    for r in replies:
        lines = apply_reply(wbk, r["text"], today)
        notes.append({"subject": r["subject"], "lines": lines or ["No check numbers found in the reply."]})
        seen.append(r["id"])
    wbk.save()
    _save(STATE, seen)
    _save(LAST, notes)
    for n in notes:
        print(n["subject"], *n["lines"], sep="\n  ")


def ack():
    """Tell the manager what their replies did. Runs only after the rebuilt dashboard passed its checks."""
    notes = _load(LAST, [])
    if not notes or not os.environ.get("DIGEST_TO"):
        return
    from weekly_digest import send
    lines = [ln for n in notes for ln in n["lines"]]
    text = "Your reply to the SMR tracker digest was applied:\n\n" + "\n".join("- " + x for x in lines)
    html_ = "<p>Your reply to the SMR tracker digest was applied:</p><ul>" + "".join(f"<li>{x}</li>" for x in lines) + "</ul>"
    send("SMR tracker: your reply was applied", text, html_, os.environ["DIGEST_TO"])
    _save(LAST, [])


if __name__ == "__main__":
    ack() if "--ack" in sys.argv else main()
