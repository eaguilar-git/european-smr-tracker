"""Reviewer checks and email replies (pipeline/checks.py, pipeline/replies.py), on a temporary workbook copy."""
import datetime as dt
import email
import os
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import checks  # noqa: E402
import replies  # noqa: E402
from apply import Applier, Workbook  # noqa: E402
from vocab import XLSX  # noqa: E402

TODAY = dt.date(2026, 12, 12)
ITEM = {"source": "wnn", "source_name": "World Nuclear News", "tier": 2, "title": "Test item",
        "url": "https://www.world-nuclear-news.org/articles/test-checks", "published": "2026-12-11"}
TEXT = "The city of Testowo signed a letter of intent with Orlen Synthos Green Energy to consider BWRX-300 units."


@pytest.fixture
def ap(tmp_path, monkeypatch):
    p = tmp_path / "wb.xlsx"
    shutil.copy(XLSX, p)
    monkeypatch.setattr(checks, "REJECTED", str(tmp_path / "rejected.json"))
    import apply
    monkeypatch.setattr(apply, "geocode", lambda site, country: (51.0, 19.0))
    return Applier(Workbook(str(p)), run_id="test", today=TODAY)


def ch(op, rid, quote, **fields):
    return {"op": op, "record_id": rid, "rule": "test", "supporting_quote": quote,
            "fields": [{"name": k, "value": v} for k, v in fields.items()]}


def new_testowo(ap):
    res = {"relevant": True, "event_date": "2026-12-01", "changes": [
        ch("new_project", "PL-TESTCK", "The city of Testowo signed a letter of intent", country="Poland",
           project="Testowo BWRX-300 study", developer_or_owner="City of Testowo", design_id="bwrx-300",
           project_type="Commercial", site="Testowo"),
        ch("add_milestone", "PL-TESTCK", "The city of Testowo signed a letter of intent", key="dev", note="City of Testowo")]}
    return ap.apply_item(ITEM, res, TEXT)


def test_flagged_change_gets_a_numbered_check(ap):
    out = new_testowo(ap)
    assert out[0]["check_no"] and "check_no" not in out[1]  # the milestone is routine
    (c,) = [c for c in checks.open_checks(ap.w) if c["record_id"] == "PL-TESTCK"]
    assert c["why"] == "new record"


def test_wrong_undoes_a_new_record_and_blocks_it(ap):
    no = new_testowo(ap)[0]["check_no"]
    lines = replies.apply_reply(ap.w, f"wrong {no}\n\nOn Mon someone wrote:\n> ok all", TODAY)
    assert lines[0].startswith(f"Check {no} undone")
    assert not ap.w.find("Projects", id="PL-TESTCK") and not ap.w.find("Milestones", id="PL-TESTCK")
    assert not ap.w.find("Coverage check", tracker_record="PL-TESTCK")
    assert ap.w.find("Change log", field=f"undo check {no}")
    assert new_testowo(ap)[0]["outcome"].startswith("held: A reviewer undid")


def test_wrong_undoes_a_setback_update_only(ap):
    text = "Testowo city council suspended the study after the budget vote."
    res = {"relevant": True, "event_date": "2026-12-10", "changes": [
        ch("add_update", "CZ-CEZ", "suspended the study after the budget vote", linked_type="Project", grade="Setback",
           update="Study suspended")]}
    before = len(ap.w.find("Updates", id="CZ-CEZ"))
    no = ap.apply_item(ITEM, res, text)[0]["check_no"]
    assert len(ap.w.find("Updates", id="CZ-CEZ")) == before + 1
    replies.apply_reply(ap.w, f"Wrong {no}", TODAY)
    assert len(ap.w.find("Updates", id="CZ-CEZ")) == before


def test_ok_confirms_and_ok_all(ap):
    no = new_testowo(ap)[0]["check_no"]
    assert replies.apply_reply(ap.w, f"ok {no}", TODAY) == [f"Check {no} confirmed."]
    assert not [c for c in checks.open_checks(ap.w) if str(c["check_no"]) == str(no)]
    assert "was not open" in replies.apply_reply(ap.w, f"ok {no}", TODAY)[0]


def test_parse_reply_words():
    assert replies.parse("OK 1, 3 and 4\nwrong 2") == ({"ok": {1, 3, 4}, "bad": {2}}, False)
    assert replies.parse("ok all")[1] and replies.parse("All ok, thanks")[1]
    assert replies.parse("thanks, looks good") == ({"ok": set(), "bad": set()}, False)


def test_reference_code_guards_replies():
    code = replies.ref_code(TODAY, "secret")
    assert replies.valid_ref(f"Re: SMR tracker weekly [ref {code}]", TODAY + dt.timedelta(days=3), "secret") == TODAY
    assert replies.valid_ref(f"Re: SMR tracker weekly [ref {code}]", TODAY, "other") is None
    assert replies.valid_ref("Re: SMR tracker weekly", TODAY, "secret") is None


def test_reply_text_stops_at_quote():
    msg = email.message_from_string("Subject: Re: x\nContent-Type: text/plain\n\nok 1\n\nOn Mon, 14 Dec 2026, SMR tracker wrote:\n> wrong 2\n")
    assert replies.reply_text(msg).strip() == "ok 1"


def test_policy_change_is_written_checked_and_undone(ap):
    text = "On 1 December 2026 the Testland parliament passed a law lifting the ban on new nuclear power plants."
    res = {"relevant": True, "event_date": "2026-12-01", "changes": [
        ch("set_policy", "Belgium", "the Testland parliament passed a law lifting the ban on new nuclear power plants",
           topic="State support for new build", status="Support law passed", strength="2", detail="Test detail.")]}
    (before,) = [d for _, d in ap.w.find("Policy", country="Belgium", topic="State support for new build")]
    out = ap.apply_item(ITEM, res, text)
    assert out[0]["outcome"] == "written" and out[0]["check_no"]
    (now,) = [d for _, d in ap.w.find("Policy", country="Belgium", topic="State support for new build")]
    assert now["status"] == "Support law passed"
    replies.apply_reply(ap.w, f"wrong {out[0]['check_no']}", TODAY)
    (back,) = [d for _, d in ap.w.find("Policy", country="Belgium", topic="State support for new build")]
    assert back["status"] == before["status"]


def test_policy_story_passes_screen_without_smr_term():
    from screen import Screener
    from vocab import load_vocab
    sc = Screener(load_vocab())
    r = sc.screen({"title": "Italian parliament approves nuclear law", "summary": "The Senate passed the enabling legislation for nuclear power in Italy."})
    assert r["decision"] == "pass" and r["reason"].startswith("Nuclear policy")
