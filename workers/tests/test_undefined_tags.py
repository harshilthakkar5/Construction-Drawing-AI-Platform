"""undefined_tags: a tag drawn that nothing on the drawings names (Warner Park
9502 bidder Q42: "Detail 1/A800 calls for TA-01. What is TA-01?")."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rfi_checks import Chunk, Page  # noqa: E402
from undefined_tags import undefined_tags  # noqa: E402

A800 = Page("p1", "d1", 1, 1, "A800")
A801 = Page("p2", "d1", 2, 2, "A801")
NAMED = "GRAB BARS, TA-02\nTOILET TISSUE DISPENSER, TA-03\nCOAT HOOK, TA-09\n"


def run(*texts, pages=(A800, A801), ocr=()):
    chunks = [Chunk(f"c{i}", pages[i % len(pages)].id, t, None, ocr=i in ocr) for i, t in enumerate(texts)]
    return undefined_tags(list(pages), chunks)[0]


def test_a_tag_left_bare_among_named_siblings_is_found():
    found = run(NAMED, "LOCKER ROOM TA-01 TA-02 TA-03")
    assert [f.facts["tag"] for f in found] == ["TA-01"]
    f = found[0]
    assert f.check_type == "undefined_tag" and f.confidence == "medium"
    assert [e["sheetNumber"] for e in f.evidence if e["role"] == "finding"] == ["A801"]
    assert "GRAB BARS, TA-02" in f.question


def test_a_legend_or_a_colon_names_a_tag():
    assert run(NAMED + "TA-01: SOAP DISPENSER", "TA-01 TA-02") == []
    assert run(NAMED, "ACCESSORY LEGEND TA-01 TA-02") == []


def test_says_nothing_without_enough_named_siblings():
    assert run("GRAB BARS, TA-02\nCOAT HOOK, TA-09", "TA-01") == []


def test_a_numbering_is_not_a_vocabulary():
    # Panel circuits: a few named, dozens bare.
    assert run("LIGHTS, K-1\nPUMP, K-2\nFAN, K-3", "K-4 K-5 K-6 K-7") == []


def test_a_scheduled_family_belongs_to_the_schedule_check():
    assert run(NAMED, "ACCESSORY SCHEDULE TA-05", "TA-01") == []


def test_references_r_values_and_sheet_numbers_are_not_tags():
    assert run(NAMED, "SEE TA-01") == []
    assert run("BATT, R-13\nFOAM, R-15\nBOARD, R-21", "3 1/2\" RIGID INSULATION R-19 MIN") == []
    sheets = (Page("p1", "d1", 1, 1, "A-101"), Page("p2", "d1", 2, 2, "A-102"))
    assert run("PLAN, A-101\nELEV, A-102\nDETAIL, A-103", "A-104", pages=sheets) == []


def test_ocr_text_can_name_a_tag_but_never_raise_one():
    assert run(NAMED, "TA-01", ocr={1}) == []


def test_a_schedule_named_for_the_family_defines_it():
    # 7528 M-601: the fans are scheduled as DF-A1, and circuited as DF-10.
    assert run(NAMED + "TOILET ACCESSORY (TA) SCHEDULE", "TA-01") == []


def test_a_row_with_the_tag_and_its_name_names_it():
    """9740 E502's device list: "DC-5 DOOR CONTACT"."""
    assert run(NAMED + "TA-01 SOAP DISPENSER", "TA-01 TA-02") == []
    assert run(NAMED + "TA-01 SEE ARCH DRAWINGS", "TA-01 TA-02") != []


def test_rows_never_make_a_family_count():
    # 7952's curtain wall list: rows alone must not turn its other CCW tags into findings.
    assert run("CCW-1 CURTAIN WALL\nCCW-2 CURTAIN WALL\nCCW-3 CURTAIN WALL", "CCW-550") == []


def test_insulation_values_are_not_a_tag_family():
    """VA San Diego GI006: "INSULATED TO A MINIMUM INSTALLED LEVEL OF R-8"."""
    named = "R-13: BATT INSULATION\nR-19: BATT INSULATION\nR-21: BATT INSULATION"
    assert run(named, "DUCTS SHALL BE INSULATED TO AN INSTALLED LEVEL OF R-8, UNLESS IN CONDITIONED SPACE") == []


def test_the_drawing_list_names_sheets_not_tags():
    listed = "SHEET INDEX\nS-100 LEGEND\nS-101 PLAN\nS-102 PLAN\nS-103 PLAN\nS-104 PLAN\nES-301 SITE LIGHTING DETAILS\nES-302 SITE LIGHTING DETAILS\nES-303 SITE LIGHTING DETAILS"
    assert run(listed, "VDOT ES-1 END SECTION") == []  # Jennie Dean C3.20: a highway department standard
