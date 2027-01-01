"""base_plates: a column on a foundation plan that the base plate schedule leaves out (Durham S1.2, HSS8x8)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from rfi_checks import Chunk, Page, run_all  # noqa: E402

SCHEDULE = '| COLUMN BASE PLATE SCHEDULE | | |\n| --- | --- |\n| HSS4x4 | 10" 3/4" |\n| HSS5x5 | 11" 3/4" |\n| W8 | 14" 1 1/4" |'
PLAN = "FOUNDATION PLAN - EAST\nCF9\nHSS8x8x1/2\nCF4\nHSS5x5x1/4\nW8x40"


def found(plan=PLAN, schedule=SCHEDULE, other="", ocr=False):
    texts = [("S1.2", plan), ("S5.1", schedule), ("S5.3", other)]
    pages = [Page(id=s, document_id="d", page_number=i, combined_page_number=i, sheet_number=s, discipline="structural", region_text=s)
             for i, (s, _) in enumerate(texts, 1)]
    chunks = [Chunk(id=s, page_id=s, text=t, bbox={"x": 0, "y": 0, "width": 9, "height": 9}, identifiers=(), ocr=ocr and s == "S1.2")
              for s, t in texts]
    findings = run_all(pages, chunks, only=["base_plate_missing"])[0]
    assert all(f.evidence[-1]["_term"] == "COLUMN BASE PLATE SCHEDULE" for f in findings)
    assert all("HSS8x8x1/2" in f.question for f in findings if f.facts["size"] == "HSS8x8")
    return [f.facts["size"] for f in findings]


def test_a_column_size_the_schedule_leaves_out():
    assert found() == ["HSS8x8"]
    assert found(schedule=SCHEDULE + "\n| HSS 8X8X3/8 | 12\" |") == []  # listed with another wall
    assert found(PLAN + "\nW12X65") == ["HSS8x8", "W12"]


@pytest.mark.parametrize("plan", [
    PLAN.replace("FOUNDATION PLAN - EAST", "ROOF FRAMING PLAN"),            # beams
    PLAN + "\nCANOPY FRAMING PLAN",                                          # both on one sheet
    PLAN.replace("FOUNDATION PLAN - EAST", "REFER TO\nFOUNDATION PLAN"),
    PLAN.replace("HSS8x8x1/2", "HSS14x6x3/8\nBP3\nCF7\nCF7\nCF7\nCF7\nCF7\nCF7\nCF7\nCF7\nHSS14x6x3/8"),                          # 8027: the plate has its own mark
    PLAN.replace("HSS8x8x1/2", "EXISTING HSS8x8x1/2"),
    PLAN.replace("HSS8x8x1/2", "(35K)\nHSS8x8x1/2"),                         # a brace and its force
    PLAN.replace("HSS8x8x1/2", 'HSS8.625X0.322\nHSS 8X1/2'),                 # no square section
])
def test_a_size_that_is_no_new_column_says_nothing(plan):
    assert found(plan) == []


@pytest.mark.parametrize("schedule", [
    SCHEDULE.replace("COLUMN BASE", "TYPICAL BRBF COLUMN BASE"),            # VA San Diego SJ532: braced frames only
    SCHEDULE.replace("| HSS5x5 | 11\" 3/4\" |\n| W8 | 14\" 1 1/4\" |", ""),  # one size is no list
    SCHEDULE + "\n| ALL OTHERS | 12\" |",
    "SEE 1/S5.1 FOR BASE PLATE SCHEDULE\nHSS4x4\nHSS5x5",
    SCHEDULE.replace("| HSS4x4 | 10\" 3/4\" |\n| HSS5x5", "| W10 | 10\" 3/4\" |\n| W12"),  # wide flanges only
])
def test_a_schedule_that_does_not_speak_for_every_column(schedule):
    assert found(schedule=schedule) == []


def test_a_plate_given_elsewhere_and_text_read_by_ocr():
    assert found(other='HSS8X8 COLUMN\nBASE PL 1"x16"x16"') == []
    assert found(ocr=True) == []
