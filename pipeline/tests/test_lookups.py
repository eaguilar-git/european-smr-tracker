"""Second look on full article text, and page checks that send only new text.

Run: python -m pytest pipeline/tests -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import collect  # noqa: E402
from collect import article_text, new_lines, page_lines  # noqa: E402
from screen import Screener, second_look  # noqa: E402
from vocab import load_vocab  # noqa: E402


@pytest.fixture(scope="module")
def sc():
    return Screener(load_vocab())


def _item(title, summary, url="https://example.org/a"):
    return {"source": "wnn", "source_name": "WNN", "tier": 3, "url": url, "title": title, "summary": summary}


BODY = ("<html><nav>Home | News | Rolls-Royce SMR | Contact</nav><h1>Utility picks site</h1>"
        "<p>The Polish utility said on Monday it had signed a letter of intent with GE Vernova Hitachi for "
        "BWRX-300 small modular reactors at a site near Wloclawek, subject to a decision in principle.</p>"
        "<ul><li><a>Related: Fusion start-up raises funds</a></li></ul></html>")


def test_second_look_passes_when_key_words_are_only_in_the_body(sc):
    it = _item("Utility picks site for new nuclear plant", "The company made an announcement on Monday.")
    it["screen"] = sc.screen(it)
    assert it["screen"]["decision"] == "out"
    n = second_look([it], sc, lambda url: article_text(BODY))
    assert n == 1
    assert it["screen"]["decision"] == "pass"
    assert it["screen"]["reason"].startswith("Full text:")
    assert "BWRX-300" in it["_article"]


def test_second_look_skips_non_nuclear_and_out_of_scope(sc):
    a = _item("Football club signs new striker", "The club signed a contract.")
    b = _item("Fusion reactor start-up signs agreement", "A tokamak developer signed an agreement.")
    for it in (a, b):
        it["screen"] = sc.screen(it)
    calls = []
    second_look([a, b], sc, lambda url: calls.append(url) or "")
    assert calls == []


def test_second_look_respects_cap_and_failed_fetch(sc):
    items = [_item(f"Nuclear news {i}", "A reactor story.", url=f"https://e.org/{i}") for i in range(5)]
    for it in items:
        it["screen"] = sc.screen(it)
    n = second_look(items, sc, lambda url: "", cap=2)
    assert n == 2
    notes = [i["screen"].get("second_look") for i in items]
    assert notes.count("article could not be fetched") == 2
    assert notes.count("skipped: over the per-run cap") == 3


def test_article_text_drops_menus_and_link_lists():
    t = article_text(BODY)
    assert "letter of intent" in t
    assert "Home | News" not in t and "Fusion start-up" not in t


def test_page_lines_and_new_lines():
    old = page_lines("<h2>Projects</h2><p>NUWARD: safety options filed 2025.</p><p>Jimmy: application filed.</p>")
    new = page_lines("<h2>Projects</h2><p>Jimmy: application filed.</p><p>NUWARD: safety options filed 2025.</p>"
                     "<p>Blue Capsule: safety options file submitted December 2026.</p>")
    assert new_lines(old, new) == ["Blue Capsule: safety options file submitted December 2026."]  # moved lines are not news
    assert new_lines(new, old) == []


def test_collect_page_source_sends_only_new_text(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "STATE", str(tmp_path))
    monkeypatch.setattr(collect, "load_sources", lambda: [
        {"id": "asnr_smr", "name": "ASNR SMR projects", "tier": 1, "kind": "page", "url": "https://x/asnr"}])
    pages = ["<p>Old line about NUWARD.</p>",
             "<p>Old line about NUWARD.</p>",
             "<p>Old line about NUWARD.</p><p>Otrera filed a safety options file.</p>",
             "<p>Otrera filed a safety options file.</p>"]
    out = []
    for body in pages:
        items, health = collect.collect(weekly=True, fetch=lambda url, b=body: (200, b))
        out.append((items, health[0]["detail"]))
    assert out[0] == ([], "baseline copy stored")
    assert out[1] == ([], "unchanged")
    items, detail = out[2]
    assert detail == "changed: 1 new line"
    assert items[0]["summary"] == "Otrera filed a safety options file." and items[0]["page_change"]
    assert out[3] == ([], "changed: lines removed only, nothing new")
