"""Relevance filter checks, using real headlines from the Phase 1 work (Dec 2026).

Run: python -m pytest pipeline/tests -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from collect import dedupe  # noqa: E402
from screen import Screener  # noqa: E402
from vocab import load_vocab  # noqa: E402


@pytest.fixture(scope="module")
def sc():
    return Screener(load_vocab())


PASS = [
    ("Fortum's NuCore Energi applies for Swedish state support for new nuclear",
     "NuCore Energi has applied to the government for state aid for 1,200 to 3,400 MW at Ävrö near Oskarshamn."),
    ("Polish ministry approves plans for Rolls-Royce SMRs",
     "The Ministry of Climate issued a decision in principle to Industria for small modular reactors."),
    ("SMR project at Temelín moves to the next phase: ČEZ submits key EIA documentation",
     "ČEZ submitted EIA documentation for the Rolls-Royce SMR at Temelín."),
    ("Blue Capsule begins building sodium test loop",
     "French start-up Blue Capsule started construction of the ELISE test rig for its high-temperature reactor."),
    ("Ontario approves construction of first BWRX-300",
     "The province approved the investment decision for the Darlington BWRX-300 reference plant."),
    ("Turkey signs agreement on small modular reactors",
     "Türkiye signed a memorandum on SMR deployment with a vendor."),
]

OUT = [
    ("Hinkley Point C reaches milestone", "EDF completed the dome on the second EPR unit."),
    ("Fusion start-up raises funds", "The company raised money for its tokamak fusion device and signed an agreement."),
    ("Uranium price rises", "Spot uranium price climbed in November."),
    ("Small modular reactors explained", "An explainer on what SMRs are and how they work."),
]


@pytest.mark.parametrize("title,summary", PASS)
def test_in_scope_items_pass(sc, title, summary):
    r = sc.screen({"title": title, "summary": summary})
    assert r["decision"] == "pass", r


@pytest.mark.parametrize("title,summary", OUT)
def test_out_of_scope_items_fail(sc, title, summary):
    r = sc.screen({"title": title, "summary": summary})
    assert r["decision"] == "out", r


def test_tracked_records_are_matched(sc):
    r = sc.screen({"title": "Blykalla files application for Norrsundet SEALER park", "summary": "Licence application submitted."})
    assert any(m.startswith("design:sealer") for m in r["matches"])
    assert any(m.startswith("project:SE-NORRS") for m in r["matches"])


def test_dedupe_keeps_highest_tier():
    items = [
        {"title": "Fortum NuCore applies for state aid", "url": "https://press/x", "tier": 3},
        {"title": "Fortum NuCore applies for state aid", "url": "https://fortum/x", "tier": 2},
    ]
    out = dedupe(items)
    assert len(out) == 1 and out[0]["url"] == "https://fortum/x" and out[0]["also"] == ["https://press/x"]


def test_vendor_name_alone_is_not_enough(sc):
    r = sc.screen({"title": "EDF signs contract for two EPR units", "summary": "The contract was signed for large reactors."})
    assert r["decision"] == "out" and "Large reactor" in r["reason"], r
