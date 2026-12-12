"""Daily run (docs/PIPELINE.md, "Daily flow").

Modes
  log-only  steps 1 to 3: collect, deduplicate, screen; write the run log and digest. The workbook is not touched.
  write     also steps 4 to 8: Claude reads each item that passed (extract.py), and every proposed change is
            checked and written to the workbook (apply.py). The workflow then rebuilds, tests and publishes.
            Needs ANTHROPIC_API_KEY; without it the run falls back to log-only.

Usage: python pipeline/run.py [--mode log-only] [--date YYYY-MM-DD] [--weekly]
"""
import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect import collect  # noqa: E402
from collect import fetch_article  # noqa: E402
from screen import Screener, second_look  # noqa: E402
from vocab import load_vocab  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(ROOT, "runs")


def model_pass(items, day):
    """Steps 4 to 8 for every item that passed the screen."""
    from apply import Applier, Workbook
    from extract import Extractor, fetch_article, load_rows, record_context
    wbk = Workbook()
    ap = Applier(wbk, run_id=f"{day}", today=day)
    ex = Extractor()
    usage = {"input": 0, "output": 0, "cache_read": 0}
    for it in [i for i in items if i["screen"]["decision"] == "pass"]:
        if it.get("page_change"):
            text = it.get("summary", "")  # only the lines that are new on the page
        else:
            text = it.pop("_article", None) or fetch_article(it["url"])
        source_text = " ".join([it.get("title") or "", it.get("summary") or "", text])
        try:
            res = ex.extract(it, text, record_context(load_rows(), it["screen"]["matches"], it["screen"]["countries"]))
        except Exception as e:  # one bad item never stops the run
            it["model"] = {"error": f"{type(e).__name__}: {e}"[:300]}
            continue
        for k in usage:
            usage[k] += (res.get("usage") or {}).get(k, 0)
        it["model"] = {k: res.get(k) for k in ("relevant", "reason", "event_date", "error")}
        if res.get("relevant"):
            it["changes"] = ap.apply_item(it, res, source_text)
            wbk.save()  # later items see this item's changes
    ap.stamp()
    wbk.save()
    return {"written": ap.written, "held": ap.held, "flagged": ap.flags, "usage": usage}


def digest_md(day, items, health, result=None, mode="log-only"):
    result = result or {}
    second = [i for i in items if i["screen"]["decision"] == "pass" and i["screen"]["reason"].startswith("Full text")]
    passed = [i for i in items if i["screen"]["decision"] == "pass"]
    out = [i for i in items if i["screen"]["decision"] == "out"]
    bad = [h for h in health if not h["ok"]]
    L = [f"# Daily run {day}", "", f"**{len(items)} new items collected, {len(passed)} passed the relevance filter, "
         f"{len(out)} out of scope.** Mode: {mode}" + (" (the workbook was not changed)." if mode == "log-only" else
         f": {len(result.get('written', []))} changes written, {len(result.get('held', []))} held, "
         f"{len(result.get('flagged', []))} flagged."),
         f"{len(second)} of the items that passed were caught only on a second look at the full article text.", ""]
    for title, key in (("Written", "written"), ("Flagged for extra care", "flagged"), ("Held (not written)", "held")):
        rows = result.get(key) or []
        if rows:
            L += [f"## {title}", "", "| Record | Change | Detail | Source |", "| --- | --- | --- | --- |"]
            for c in rows:
                det = "; ".join(f"{k}={v}" for k, v in c["fields"].items())[:160].replace("|", "/")
                extra = c.get("flag") if key == "flagged" else (c["outcome"] if key == "held" else "")
                L.append(f"| {c['record_id']} | {c['op']} | {det}{' (' + extra + ')' if extra else ''} | [link]({c['item']}) |")
            L.append("")
    if passed:
        L += ["## Passed the relevance filter", "", "| Source | Item | Why |", "| --- | --- | --- |"]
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
    if a.mode == "write" and not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY not set: running log-only")
        a.mode = "log-only"
    day = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    items, health = collect(today=day, weekly=True if a.weekly else None)
    sc = Screener(load_vocab())
    for it in items:
        it["screen"] = sc.screen(it)
    looked = second_look(items, sc, fetch_article)
    result = {}
    if a.mode == "write":
        result = model_pass(items, day)
    os.makedirs(RUNS, exist_ok=True)
    name, n = f"{day}", 2
    while os.path.exists(os.path.join(RUNS, name + ".json")):  # a second run on the same day keeps the first log
        name, n = f"{day}-{n}", n + 1
    with open(os.path.join(RUNS, name + ".json"), "w", encoding="utf-8") as f:
        logged = [{k: v for k, v in i.items() if not k.startswith("_")} for i in items]  # article text is not kept
        json.dump({"date": day.isoformat(), "mode": a.mode, "health": health, "second_look_fetches": looked,
                   "items": logged, **result}, f,
                  ensure_ascii=False, indent=1)
    with open(os.path.join(RUNS, name + ".md"), "w", encoding="utf-8") as f:
        f.write(digest_md(day, items, health, result, a.mode))
    n = sum(1 for i in items if i["screen"]["decision"] == "pass")
    print(f"{day}: {len(items)} items, {n} passed ({looked} articles read for a second look), {sum(1 for h in health if not h['ok'])} sources failed")


if __name__ == "__main__":
    main()
