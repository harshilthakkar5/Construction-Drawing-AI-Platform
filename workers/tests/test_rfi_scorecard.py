"""benchmarks/rfi_scorecard.py: a scorecard that counts the wrong finding as a hit
reports progress that is not there."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks"))

import rfi_scorecard  # noqa: E402

Q = {"id": "q", "set": "s", "type": "value_conflict", "findable": True,
     "sheets": ["FS4|FS7"], "mentions": ["recess|depress"]}


def f(sheets, subject="Floor recess differs", question="FS4 says 8, FS7 says 7."):
    return {"checkType": "c", "subject": subject, "question": question,
            "evidence": [{"sheetNumber": s} for s in sheets]}


def test_a_finding_needs_the_sheet_and_the_words():
    assert rfi_scorecard.matches(Q, f(["FS7"]))
    assert not rfi_scorecard.matches(Q, f(["A1.01"]))
    assert not rfi_scorecard.matches(Q, f(["FS4"], subject="Wall type", question="Which wall?"))


def test_a_wildcard_sheet_matches_a_series_only():
    q = {**Q, "sheets": ["A3*"], "mentions": []}
    assert rfi_scorecard.matches(q, f(["A308"]))
    assert not rfi_scorecard.matches(q, f(["A101", "S3.01"]))


def test_a_question_the_drawings_cannot_reveal_is_never_a_miss():
    q = {**Q, "findable": False, "whyNot": "specs"}
    rows = rfi_scorecard.score([q, Q], {"s": []})["rows"]
    assert [r["result"] for r in rows] == ["not findable", "miss"]


def test_every_question_in_the_key_is_scorable():
    key = json.loads(rfi_scorecard.KEY.read_text())
    sets = {s["id"] for s in key["sets"]}
    for q in key["questions"]:
        assert q["set"] in sets, q["id"]
        assert q["findable"] == bool(q.get("sheets")), q["id"]
        assert q["findable"] or q["whyNot"] in {"specs", "answer_in_drawings", "delegated", "out_of_scope", "design_choice"}, q["id"]


def test_a_finding_judged_false_is_never_the_hit():
    """9782 Parks: a review's false "W4.2 not in the schedule" counted as bidder Q50's hit."""
    findings = {"s": [f(["FS7"])]}
    false = [{"set": "s", "check": "c", "subject": "Floor recess differs", "verdict": "false"}]
    assert rfi_scorecard.score([Q], rfi_scorecard.without_false(findings, false))["rows"][0]["result"] == "miss"
    real = [{**false[0], "verdict": "real"}]
    assert rfi_scorecard.score([Q], rfi_scorecard.without_false(findings, real))["rows"][0]["result"] == "hit"
