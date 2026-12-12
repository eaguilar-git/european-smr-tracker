"""Safeguard and write checks, using changes we made by hand in Phase 1 as the known answers.

Runs on a temporary copy of the workbook; the real workbook is never touched.
"""
import datetime as dt
import os
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from apply import Applier, Workbook  # noqa: E402
from vocab import XLSX  # noqa: E402

TODAY = dt.date(2026, 12, 12)
ITEM = {"source": "wnn", "source_name": "World Nuclear News", "tier": 3, "title": "Test item",
        "url": "https://www.world-nuclear-news.org/articles/test-item", "published": "2026-12-11"}


@pytest.fixture
def ap(tmp_path):
    p = tmp_path / "wb.xlsx"
    shutil.copy(XLSX, p)
    return Applier(Workbook(str(p)), run_id="test", today=TODAY)


def ch(op, rid, quote, **fields):
    return {"op": op, "record_id": rid, "rule": "test", "supporting_quote": quote,
            "fields": [{"name": k, "value": v} for k, v in fields.items()]}


TEXT = ("Fortum's NuCore Energi has applied to the government for state support for new nuclear capacity of "
        "1,200 to 3,400 MW at Ävrö, next to Oskarshamn. The application was submitted on 27 August. "
        "ČEZ submitted the EIA documentation for the Temelín SMR to the Ministry of the Environment on 12 October.")


def test_new_project_with_milestones_is_written_and_logged(ap):
    # Recreate SE-AVRO under a new id the way the pipeline would; the near-duplicate check must stop it.
    res = {"relevant": True, "event_date": "2026-08-27", "source_organisation": "World Nuclear News", "changes": [
        ch("new_project", "SE-NUCORE", "NuCore Energi has applied to the government for state support",
           country="Sweden", project="NuCore Energi, Ävrö (Oskarshamn)", developer_or_owner="NuCore Energi (Fortum)",
           design_id="none", project_type="Commercial", site="Ävrö, Oskarshamn")]}
    out = ap.apply_item(ITEM, res, TEXT)
    assert out[0]["outcome"].startswith("held: Possible duplicate of SE-AVRO")


def test_milestone_already_met_is_held(ap):
    res = {"relevant": True, "event_date": "2026-10-12", "changes": [
        ch("add_milestone", "CZ-CEZ", "ČEZ submitted the EIA documentation for the Temelín SMR", key="approvals",
           note="EIA documentation submitted")]}
    out = ap.apply_item(ITEM, res, TEXT)
    assert "already met" in out[0]["outcome"]


def test_quote_must_appear_in_source(ap):
    res = {"relevant": True, "event_date": "2026-10-12", "changes": [
        ch("add_update", "CZ-CEZ", "ČEZ took a final investment decision on the Temelín SMR",
           linked_type="Project", grade="Binding", update="FID taken")]}
    out = ap.apply_item(ITEM, res, TEXT)
    assert "quote not found" in out[0]["outcome"]


def test_valid_update_is_written_with_source_and_change_log(ap):
    res = {"relevant": True, "event_date": "2026-03-02", "source_organisation": "World Nuclear News", "changes": [
        ch("add_update", "CZ-CEZ", "ČEZ submitted the EIA documentation for the Temelín SMR to the Ministry",
           linked_type="Project", grade="Formal step", update="Test update for the Temelín SMR")]}
    out = ap.apply_item(ITEM, res, TEXT)
    assert out[0]["outcome"] == "written" and out[0]["source_id"].startswith("WNN_20261212_")
    w = ap.w
    assert w.find("Updates", id="CZ-CEZ", update="Test update for the Temelín SMR")
    assert w.find("Sources", source_id=out[0]["source_id"])
    assert w.find("Change log", record_id="CZ-CEZ", field="update")
    assert "rests on trade press only" in out[0]["flag"]


def test_future_date_and_bad_values_are_held(ap):
    res = {"relevant": True, "event_date": "2027-03-01", "changes": [
        ch("add_update", "CZ-CEZ", "ČEZ submitted the EIA documentation for the Temelín SMR",
           linked_type="Project", grade="Formal step", update="x")]}
    assert "Date" in ap.apply_item(ITEM, res, TEXT)[0]["outcome"]
    res = {"relevant": True, "event_date": "2026-10-12", "changes": [
        ch("set_project_field", "CZ-CEZ", "ČEZ submitted the EIA documentation for the Temelín SMR",
           financing_level="7")]}
    assert "financing_level" in ap.apply_item(ITEM, res, TEXT)[0]["outcome"]


def test_new_project_and_its_milestones_in_one_answer(ap):
    text = "The city of Testowo signed a letter of intent with Orlen Synthos Green Energy to consider BWRX-300 units at the EC4 heat plant site."
    res = {"relevant": True, "event_date": "2026-12-01", "source_organisation": "World Nuclear News", "changes": [
        ch("new_project", "PL-TESTLD", "The city of Testowo signed a letter of intent with Orlen Synthos Green Energy",
           country="Poland", project="Testowo BWRX-300 study", developer_or_owner="City of Testowo",
           design_id="bwrx-300", project_type="Commercial", site="EC4 heat plant site"),
        ch("add_milestone", "PL-TESTLD", "The city of Testowo signed a letter of intent with Orlen Synthos Green Energy",
           key="dev", note="City of Testowo"),
    ]}
    out = ap.apply_item(ITEM, res, text)
    assert [o["outcome"] for o in out] == ["written", "written"], out
    assert ap.w.find("Coverage check", tracker_record="PL-TESTLD")


LODZ = "Orlen Synthos Green Energy signed a letter of intent with the City of Testowo to assess deploying BWRX-300 units."


def test_same_developer_at_a_new_site_is_not_a_duplicate(ap, monkeypatch):
    import apply
    monkeypatch.setattr(apply, "geocode", lambda site, country: (51.76, 19.46))
    res = {"relevant": True, "event_date": "2026-11", "changes": [
        ch("new_project", "PL-TESTLD", "signed a letter of intent with the City of Testowo", country="Poland",
           project="Testowo BWRX-300", developer_or_owner="Orlen Synthos Green Energy", design_id="bwrx-300",
           project_type="Commercial", site="Testowo")]}
    out = ap.apply_item(ITEM, res, LODZ)
    assert out[0]["outcome"] == "written"
    (r, d), = ap.w.find("Projects", id="PL-TESTLD")
    assert (d["lat"], d["lon"]) == (51.76, 19.46)


def test_site_change_moves_pin_and_renames(ap, monkeypatch):
    import apply
    monkeypatch.setattr(apply, "geocode", lambda site, country: (48.49, 3.5))
    text = "Newcleo will build its demonstration reactor at Nogent-sur-Seine."
    (r, d), = ap.w.find("Projects", id="FR-NEWCLEO")
    h = ap.w.hdr("Projects")
    r[h.index("site")].value, r[h.index("project")].value = "Savigny-en-Véron", "newcleo demonstrator, Savigny-en-Véron"
    res = {"relevant": True, "event_date": "2026-12", "changes": [
        ch("set_project_field", "FR-NEWCLEO", "build its demonstration reactor at Nogent-sur-Seine", site="Nogent-sur-Seine")]}
    out = ap.apply_item(ITEM, res, text)
    assert out[0]["outcome"] == "written"
    (r, d), = ap.w.find("Projects", id="FR-NEWCLEO")
    assert (d["lat"], d["lon"], d["project"]) == (48.49, 3.5, "newcleo demonstrator, Nogent-sur-Seine")


def test_same_event_from_a_second_outlet_is_held(ap):
    # RO-DOIC already has the 9 Dec 2026 setback (Nuclearelectrica ends NuScale); WNN reports it again in other words.
    text = "Nuclearelectrica has ended its partnership with NuScale for the Doicesti project."
    res = {"relevant": True, "event_date": "2026-12", "changes": [
        ch("add_update", "RO-DOIC", "Nuclearelectrica has ended its partnership with NuScale", linked_type="Project",
           date="2026-12", grade="Setback", update="Nuclearelectrica ended its partnership with NuScale.")]}
    out = ap.apply_item(ITEM, res, text)
    assert out[0]["outcome"].startswith("held: Likely the same event"), out
