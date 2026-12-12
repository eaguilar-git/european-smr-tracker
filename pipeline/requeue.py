"""Puts a failed day's articles back in the queue (docs/PIPELINE.md, "Daily flow", step 9).

Called by the workflow when the build or the browser checks fail and the day's workbook changes are thrown
away. Every item that went to Claude that day is marked unread again, so the next run tries it again:
  rss items   their address is removed from state/seen.json
  page items  the page's saved copy and fingerprint go back to the last committed version, so the same
              new lines are found again
An item that has now failed twice is set aside instead: it stays marked as read, is listed in
state/set_aside.json and is named in the day's digest for a person to look at.

Usage: python pipeline/requeue.py runs/DATE.json           (the run log of the failed day)
       python pipeline/requeue.py --clear runs/DATE.json   (after a good build: forget past failures of
                                                             the items that went through)
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect  # noqa: E402
from collect import _load, _save, norm_url  # noqa: E402

MAX_TRIES = 2


def _committed(path):
    """A file's content at the last commit, or None if it was not committed."""
    r = subprocess.run(["git", "show", f"HEAD:./{path}"], capture_output=True, text=True,
                       cwd=os.path.dirname(collect.STATE))
    return r.stdout if r.returncode == 0 else None


def _key(it):
    return f"page:{it['source']}:{it['summary'][:200]}" if it.get("page_change") else norm_url(it["url"])


def clear(log):
    tries = _load("retries.json", {})
    for it in log["items"]:
        if it["screen"]["decision"] == "pass":
            tries.pop(_key(it), None)
    _save("retries.json", tries)


def requeue(log, committed=_committed):
    seen = _load("seen.json", {})
    pages = _load("pages.json", {})
    tries = _load("retries.json", {})
    aside = _load("set_aside.json", {})
    old_pages = json.loads(committed("state/pages.json") or "{}")
    back, set_aside = [], []
    for it in log["items"]:
        if it["screen"]["decision"] != "pass":
            continue
        key = _key(it)
        tries[key] = tries.get(key, 0) + 1
        if tries[key] >= MAX_TRIES:
            aside[key] = {"title": it["title"], "url": it["url"], "date": log["date"], "tries": tries.pop(key)}
            set_aside.append(it)
            continue
        if it.get("page_change"):
            sid = it["source"]
            text = committed(f"state/pages/{sid}.txt")
            if text is not None:
                with open(os.path.join(collect.STATE, "pages", sid + ".txt"), "w", encoding="utf-8") as f:
                    f.write(text)
            if sid in old_pages:
                pages[sid] = old_pages[sid]
        else:
            seen.pop(key, None)
        back.append(it)
    _save("seen.json", seen)
    _save("pages.json", pages)
    _save("retries.json", tries)
    _save("set_aside.json", aside)
    return back, set_aside


def main(path):
    with open(path, encoding="utf-8") as f:
        log = json.load(f)
    back, aside = requeue(log)
    md = os.path.splitext(path)[0] + ".md"
    L = ["", "## Build or browser checks failed", "",
         "The workbook and dashboard were left as they were before this run, so none of the changes above were kept.",
         f"{len(back)} items go back in the queue and will be read again at the next run."]
    if aside:
        L += ["", "**Set aside after failing twice (please look at these):**", ""]
        L += [f"- [{i['title']}]({i['url']})" for i in aside]
    with open(md, "a", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print(f"requeued {len(back)}, set aside {len(aside)}")


if __name__ == "__main__":
    if sys.argv[1] == "--clear":
        with open(sys.argv[2], encoding="utf-8") as f:
            clear(json.load(f))
    else:
        main(sys.argv[1])
