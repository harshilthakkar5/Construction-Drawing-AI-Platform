"""existing_joints: new footings set against an existing foundation with nothing joining them (Rockford S101, S102)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import rfi_review  # noqa: E402
from existing_joints import answered, meetings  # noqa: E402
from rfi_checks import Chunk, Page, run_all  # noqa: E402

FILL = "GENERAL NOTE TEXT " * 30
MEET = "BOTTOM OF NEW\nFOOTING TO MATCH\nBOTTOM OF EXIST.\nFOOTING, TYP."
SHEETS = ("S101", "S102", "S401", "A101")
# S401 details 1 and 7: the new SLAB dowelled to the old slab and wall.
SLAB = ("NEW TO EXISTING SLAB\nDRILL AND EPOXY #4 x 2'-0\"\nLONG @ 24\" O.C. (1'-0\" INTO\nEXIST.)\n" + FILL
        + "\nNEW CONC. SLAB\nON GRADE, SEE PLAN\n#4 x 4'-0\" BENT DOWELS\nDRILL & EPOXY 6\"\nINTO EXIST. CONCRETE WALL")


def found(details="", plan=MEET, index=(), thin=False, ocr=False):
    pages = [Page(id=s, document_id="d", page_number=i, combined_page_number=i, sheet_number=s,
                  discipline="structural" if s[0] == "S" else "architectural", region_text=s)
             for i, s in enumerate(SHEETS, 1)]
    text = dict.fromkeys(SHEETS, FILL)
    text["S101"] += "\n" + plan
    text["S401"] = "X" if thin else FILL + "\n" + details
    if index:
        text["A101"] += "\nSHEET INDEX\n" + "\n".join(f"{s} TITLE" for s in index)
    chunks = [Chunk(id=s, page_id=s, text=t, bbox={"x": 0, "y": 0, "width": 9, "height": 9}, identifiers=(), ocr=ocr)
              for s, t in text.items()]
    return run_all(pages, chunks, only=["existing_foundation_joint"])[0]


def test_a_new_footing_against_the_old_one_with_no_joint():
    (f,) = found(SLAB)
    assert f.confidence == "medium" and "S101" in f.subject and "existing" in f.question
    assert found(plan="STEP B.O.FTG TO MATCH\nELEVATION OF EXISTING\nFTG. (APPROX. 8\")")
    assert found(plan="NEW FOOTING ABUTS\nEXISTING FOUNDATION")


def test_ocr_text_may_raise_it_and_the_question_says_so():
    assert "read by OCR" in found(ocr=True)[0].question


@pytest.mark.parametrize("note", [
    "DRILLED AND EPOXY REBAR\nFROM FOOTING AND\nFOUNDATION WALL INTO THE\nEXISTING.",      # Rockford Addendum 3
    "EXISTING.\nFOUNDATION WALL INTO THE\nFROM FOOTING AND\nDRILLED AND EPOXY REBAR\nSEE DETAIL 3/S401.",   # as OCR reads it
    "NEW FOOTING AT EXISTING FOOTING",                                                    # 9782 Parks S501
    "NEW TO EXISTING\nFOUNDATION CONNECTION",                                              # 8981 S-501
    "SLAB ON GRADE\nIN NEW CURB, DRILL\nAND EPOXY INTO\nFACE OF EXISTING\nFOOTING",          # State Center S101
    "(E) FDN WALL - SEE PLAN\n#5 DOWELS @ 12\" OC x\n3'-6\"",                                # 9289 DS502
    "JOINT\n4\" SEPERATION\nTOF=-2'-6\"",                                                 # Meridian S1.01, as spelled
    "1/2\" ISOLATION JOINT WITH\nEXISTING GRADE BEAM",                                     # 8238 S-511
])
def test_a_joint_anywhere_in_the_structural_set_answers_it(note):
    assert answered(note) and found(note) == []


@pytest.mark.parametrize("plan", [
    "EXISTING SPREAD FOOTING OF MMB ANNEX. BEARING\nELEVATION APPROX. +897', V.I.F.",       # 7952: the neighbour's
    "WHERE NEW FOOTINGS ABUT EXISTING FOOTINGS, STEP THE NEW FOOTING",                     # 9361 general note
    "AT ENLARGED OPENING. MATCH\nELEVATION OF GIRTS WITH EXISTING\nFOUNDATION AND\nFRAMING PLANS",  # 9086: a sheet title
    "EXISTING FOUNDATION\nTO BE REMOVED",
    "CONTRACTOR SHALL VERIFY THE LOCATION AND ELEVATION OF ANY EXISTING FOUNDATIONS.",
])
def test_notes_that_set_no_new_footing_against_it(plan):
    assert meetings(plan) == [] and found(plan=plan) == []


def test_silent_when_the_structural_set_was_not_all_read():
    assert found(thin=True) == []
    assert found(index=("S101", "S102", "S401", "S501", "A101")) == []  # S501 was never uploaded
    assert found(index=SHEETS)


def test_reviews_run_it_and_its_subject_is_in_scope():
    assert "existing_foundation_joint" in rfi_review.SHEET_CODE_CHECKS
    assert rfi_review.out_of_scope_topic({"element": found()[0].subject}, ["rebar"]) is None
