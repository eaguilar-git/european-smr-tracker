"""Collect and deduplicate (docs/PIPELINE.md, "Daily flow", steps 1 and 2).

rss sources: every item not seen before.
page sources: the page is read as lines of text (one per paragraph, heading, list item or table row). The last
  copy is kept in pipeline/state/pages/<id>.txt. When the page changes, only the lines that are new since the last
  copy are collected, as one item; a change that only removes lines raises no item.
State lives in pipeline/state/ (seen.json, pages.json, pages/) and is committed after each run.
"""
import datetime as dt
import hashlib
import html
import json
import os
import re

import feedparser
import requests
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state")
UA = "european-smr-tracker/1.0 (+https://github.com/eaguilar-git/european-smr-tracker)"
TIMEOUT = 30


def _load(name, default):
    p = os.path.join(STATE, name)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return default


def _save(name, data):
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)


def _page_text(sid):
    p = os.path.join(STATE, "pages", sid + ".txt")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return f.read().split("\n")


def _save_page_text(sid, lines):
    os.makedirs(os.path.join(STATE, "pages"), exist_ok=True)
    with open(os.path.join(STATE, "pages", sid + ".txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def load_sources():
    with open(os.path.join(HERE, "sources.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)["sources"]


def norm_url(u):
    u = (u or "").strip()
    u = re.sub(r"[?#].*$", "", u) if "rss=feed" not in u else u
    u = re.sub(r"^https?://(www\.)?", "https://", u)
    u = u.replace("wnn.world-nuclear.org", "world-nuclear-news.org")
    return u.rstrip("/").lower()


def strip_html(s):
    s = re.sub(r"<script.*?</script>|<style.*?</style>", " ", s or "", flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


BLOCK_END = re.compile(r"</(?:p|div|li|h[1-6]|tr|td|th|section|article|dd|dt|blockquote)>|<br\s*/?>", re.I)
PAGE_CHARS = 4000  # cap on the new text sent on from one page change


def page_lines(body):
    """A page as a list of text lines, one per block, without repeats or empty lines."""
    body = re.sub(r"<script.*?</script>|<style.*?</style>|<nav.*?</nav>|<footer.*?</footer>", " ", body or "",
                  flags=re.S | re.I)
    out, seen = [], set()
    for chunk in BLOCK_END.split(body):
        t = strip_html(chunk)
        if len(t) > 2 and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def new_lines(old, new):
    """Lines on the new page that were not on the old one, in page order (moved lines are not news)."""
    before = set(old)
    return [x for x in new if x not in before]


PARA_MIN = 80  # a line this long reads as body text; shorter lines are mostly menus, links and captions


def article_text(body):
    """The body text of an article page: its paragraph-length lines. Menus, link lists and 'related stories'
    boxes are mostly short lines, so they drop out. Falls back to the whole page text if nothing is that long."""
    paras = [x for x in page_lines(body) if len(x) >= PARA_MIN]
    return "\n".join(paras) if paras else strip_html(body)


def fetch_article(url, fetch=None):
    """Downloads an article inside the run (GitHub Actions, in memory) and returns its body text. Nothing is saved."""
    try:
        status, body = (fetch or _fetch)(url)
        if status == 200:
            return article_text(body)
    except Exception:  # noqa: BLE001  a failed fetch falls back to the feed summary
        pass
    return ""


def _date(entry):
    for k in ("published_parsed", "updated_parsed"):
        t = entry.get(k)
        if t:
            return dt.date(t.tm_year, t.tm_mon, t.tm_mday).isoformat()
    return None


def collect(today=None, weekly=None, fetch=None):
    """Returns (items, health). `fetch` can be swapped for tests: fetch(url) -> (status, text)."""
    today = today or dt.date.today()
    weekly = today.weekday() == 0 if weekly is None else weekly  # weekly sources on Mondays
    fetch = fetch or _fetch
    seen = _load("seen.json", {})
    pages = _load("pages.json", {})
    items, health = [], []
    for s in load_sources():
        if s.get("enabled") is False:
            continue
        if s.get("every") == "weekly" and not weekly:
            continue
        try:
            status, body = fetch(s["url"])
        except Exception as e:  # network errors are reported, never fatal
            health.append({"source": s["id"], "ok": False, "detail": str(e)[:200]})
            continue
        if status != 200:
            health.append({"source": s["id"], "ok": False, "detail": f"HTTP {status}"})
            continue
        if s["kind"] == "rss":
            feed = feedparser.parse(body)
            n = 0
            for e in feed.entries:
                key = norm_url(e.get("link"))
                if not key or key in seen:
                    continue
                seen[key] = today.isoformat()
                n += 1
                items.append({"source": s["id"], "source_name": s["name"], "tier": s["tier"],
                              "url": e.get("link"), "title": strip_html(e.get("title")),
                              "summary": strip_html(e.get("summary") or e.get("description"))[:2000],
                              "published": _date(e)})
            health.append({"source": s["id"], "ok": bool(feed.entries), "detail": f"{len(feed.entries)} entries, {n} new"
                           if feed.entries else "feed parsed but empty: check the address"})
        else:
            lines = page_lines(body)
            fp = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
            prev = _page_text(s["id"])
            if prev is None:  # first visit, or first visit since copies were kept: store a baseline only
                detail, added = "baseline copy stored", []
            elif pages.get(s["id"]) == fp:
                detail, added = "unchanged", []
            else:
                added = new_lines(prev, lines)
                detail = (f"changed: {len(added)} new line" + ("s" if len(added) != 1 else "")) if added else "changed: lines removed only, nothing new"
            pages[s["id"]] = fp
            _save_page_text(s["id"], lines)
            if added:
                text = "\n".join(added)
                items.append({"source": s["id"], "source_name": s["name"], "tier": s["tier"], "url": s["url"],
                              "title": f"{s['name']}: new text on the page",
                              "summary": text[:PAGE_CHARS] + (" [cut]" if len(text) > PAGE_CHARS else ""),
                              "published": today.isoformat(), "page_change": True, "new_lines": len(added)})
            health.append({"source": s["id"], "ok": True, "detail": detail})
    _save("seen.json", seen)
    _save("pages.json", pages)
    return dedupe(items), health


def dedupe(items):
    """Groups stories about the same event: same normalised title words from different outlets.
    Keeps the highest-tier (lowest number) source as the lead, the others as `also`."""
    def key(it):
        w = re.findall(r"[a-z0-9]+", (it.get("title") or "").lower())
        stop = {"the", "a", "an", "of", "for", "to", "in", "on", "and", "with", "at", "its", "new"}
        return " ".join(sorted(x for x in w if x not in stop))[:120]
    groups = {}
    for it in items:
        groups.setdefault(key(it) or it["url"], []).append(it)
    out = []
    for g in groups.values():
        g.sort(key=lambda x: x["tier"])
        lead = dict(g[0])
        if len(g) > 1:
            lead["also"] = [x["url"] for x in g[1:]]
        out.append(lead)
    return out


def _fetch(url):
    r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    return r.status_code, r.text
