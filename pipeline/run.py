"""Daily run (docs/PIPELINE.md, "Daily flow").

Modes
  log-only  steps 1 to 3: collect, deduplicate, screen; write the run log and digest. The workbook is not touched.
  write     all ten steps (match, classify, extract, validate, write, build, publish). Not built yet.

Usage: python pipeline/run.py [--mode log-only] [--date YYYY-MM-DD] [--weekly]
"""
import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect import collect  # noqa: E402
from screen import Screener  # noqa: E402
from vocab import load_vocab  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(ROOT, "runs")


def digest_md(day, items, health):
    passed = [i for i in items if i["screen"]["decision"] == "pass"]
    out = [i for i in items if i["screen"]["decision"] == "out"]
    bad = [h for h in health if not h["ok"]]
    L = [f"# Daily run {day}", "", f"**{len(items)} new items collected, {len(passed)} passed the relevance filter, "
         f"{len(out)} out of scope.** Mode: log-only (the workbook was not changed).", ""]
    if passed:
        L += ["## Passed (would go to the model pass)", "", "| Source | Item | Why |", "| --- | --- | --- |"]
        for i in passed:
            t = (i["title"] or "").replace("|", "/")
            L.append(f"| {i['source_name']} | [{t}]({i['url']}) | {i['screen']['reason']} |")
        L.append("")
    if bad:
        L += ["## Sources that failed", "", "| Source | Detail |", "| --- | --- |"]
        L += [f"| {h['source']} | {h['detail']} |" for h in bad]
        L.append("")
    if out:
        L += ["## Out of scope (first 40)", ""]
        L += [f"- {(i['title'] or '')[:110]}: {i['screen']['reason']}" for i in out[:40]]
        L.append("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="log-only", choices=["log-only", "write"])
    ap.add_argument("--date")
    ap.add_argument("--weekly", action="store_true")
    a = ap.parse_args(argv)
    if a.mode == "write":
        sys.exit("write mode is not built yet: run with --mode log-only")
    day = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    items, health = collect(today=day, weekly=True if a.weekly else None)
    sc = Screener(load_vocab())
    for it in items:
        it["screen"] = sc.screen(it)
    os.makedirs(RUNS, exist_ok=True)
    with open(os.path.join(RUNS, f"{day}.json"), "w", encoding="utf-8") as f:
        json.dump({"date": day.isoformat(), "mode": a.mode, "health": health, "items": items}, f,
                  ensure_ascii=False, indent=1)
    with open(os.path.join(RUNS, f"{day}.md"), "w", encoding="utf-8") as f:
        f.write(digest_md(day, items, health))
    n = sum(1 for i in items if i["screen"]["decision"] == "pass")
    print(f"{day}: {len(items)} items, {n} passed, {sum(1 for h in health if not h['ok'])} sources failed")


if __name__ == "__main__":
    main()
