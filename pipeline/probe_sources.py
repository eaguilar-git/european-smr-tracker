"""Tries candidate addresses for sources from GitHub's network and writes runs/probe.md.

Used when a source fails: list candidates in pipeline/probe_candidates.yaml, run the "Probe sources" workflow,
then read runs/probe.md. Addresses are fetched exactly as the daily run fetches them (same User-Agent),
so a site that refuses automated readers shows up here as it would in the daily run.
"""
import os
import sys

import feedparser
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect import _fetch, article_text  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def probe(url):
    try:
        status, body = _fetch(url)
        feed = feedparser.parse(body)
        n = len(feed.entries)
        first = feed.entries[0].get("title", "")[:70] if n else article_text(body)[:70]
        return f"HTTP {status}, {len(body)} chars, {n} feed entries, starts: {first!r}"
    except Exception as e:  # noqa: BLE001
        return f"error {type(e).__name__}: {str(e)[:120]}"


def main():
    with open(os.path.join(HERE, "probe_candidates.yaml"), encoding="utf-8") as f:
        cands = yaml.safe_load(f)
    L = ["# Source probe", ""]
    for sid, urls in cands.items():
        L += [f"## {sid}", ""]
        L += [f"- {u}: {probe(u)}" for u in urls]
        L.append("")
    os.makedirs(os.path.join(os.path.dirname(HERE), "runs"), exist_ok=True)
    with open(os.path.join(os.path.dirname(HERE), "runs", "probe.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
