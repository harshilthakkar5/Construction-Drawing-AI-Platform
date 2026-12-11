"""footing_sizes: a footing detail printing a different width from the schedule
mark the plan puts at it (Warner Park 9502 bidder Q38: S200 tags the stoop
footing W24 = 2'-4" on S002, detail 2/S800 shows "20\"x12\" FTG")."""

import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from footing_sizes import findings, inches, schedule_widths  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

SCHEDULE = ("WALL FOOTING SCHEDULE\nMARK\nCONTINUOUS FOOTING DIMENSIONS\nWIDTH\nTHICKNESS\n"
            "W24\n2' - 4\"\n1' - 0\"\n(3) #5; B, CONT\nW30\n3' - 0\"\n1' - 0\"\n(3) #6; B, CONT")


def test_lengths_and_schedule_rows():
    assert inches("2' - 4\"") == 28 and inches("20\"") == 20 and inches("(3) #5") is None
    assert schedule_widths(SCHEDULE) == {"W24": 28, "W30": 36}
    assert schedule_widths("SEE WALL FOOTING SCHEDULE\nWIDTH\nW24\n2' - 4\"\nW30\n3' - 0\"") == {}
    assert schedule_widths("WALL FOOTING SCHEDULE\nWIDTH\nW24\n2' - 4\"") == {}  # one row is not a schedule


def _project(detail_note: str, tag_offset: float = 20, second_tag: str | None = None):
    doc = fitz.open()
    plan = doc.new_page(width=1200, height=900)
    plan.insert_text((500, 500), "2", fontsize=9)
    plan.insert_text((494, 512), "S800", fontsize=9)
    plan.insert_text((500 + tag_offset, 525), "W24", fontsize=9)
    if second_tag:
        plan.insert_text((520, 545), second_tag, fontsize=9)
    det = doc.new_page(width=1200, height=900)
    det.insert_text((200, 300), detail_note, fontsize=9)
    det.insert_text((150, 420), "2", fontsize=20)
    det.insert_text((200, 420), "TYPICAL STOOP", fontsize=14)
    det.insert_text((200, 440), "SCALE: 3/4\" = 1'-0\"", fontsize=8)
    pages = [Page("p1", "d1", 1, 1, "S200", sheet_kind="plan"), Page("p2", "d1", 2, 2, "S800", sheet_kind="detail"),
             Page("p3", "d1", 3, 3, "S002", sheet_kind="schedule")]
    chunks = [Chunk("c1", "p3", SCHEDULE, {"x": 1, "y": 2, "width": 3, "height": 4})]
    return pages, chunks, lambda doc_id, n: doc[n - 1] if n <= 2 else None


def test_a_detail_wider_or_narrower_than_the_tagged_mark_is_found():
    found, _ = findings(*_project("20\"x12\" FTG WITH (2) #4 CONT"))
    assert len(found) == 1
    f = found[0]
    assert f.check_type == "footing_size_conflict" and f.confidence == "medium"
    assert f.facts["mark"] == "W24" and f.facts["scheduleWidth"] == 28 and f.facts["detailWidth"] == 20
    assert f.facts["detail"] == "2/S800" and f.facts["schedule"] == "S002"
    assert {e["sheetNumber"] for e in f.evidence} == {"S200", "S800", "S002"}
    assert "2'-4\"" in f.question and "1'-8\"" in f.question


def test_agreeing_or_unprinted_widths_say_nothing():
    assert findings(*_project("2'-4\" WIDE FOOTING"))[0] == []
    assert findings(*_project("CONT FOOTING SEE PLAN"))[0] == []


def test_a_tag_too_far_or_two_tags_alike_near_says_nothing():
    assert findings(*_project("20\"x12\" FTG", tag_offset=120))[0] == []
    assert findings(*_project("20\"x12\" FTG", second_tag="W30"))[0] == []
