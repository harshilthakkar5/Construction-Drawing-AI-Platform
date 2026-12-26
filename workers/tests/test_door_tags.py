"""door_tags: a door the door schedule lists that no plan tags (Warner Park 9502
bidder Q41: "Where is opening 105D-4 on A101?")."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rfi_checks import Chunk, Page  # noqa: E402
from door_tags import doors_not_on_plans  # noqa: E402

A101 = Page("p1", "d1", 1, 1, "A101", sheet_kind="plan")
A500 = Page("p2", "d1", 2, 2, "A500", sheet_kind="elevation")
A610 = Page("p3", "d1", 3, 3, "A610", sheet_kind="schedule")
PAGES = (A101, A500, A610)
SCHEDULE = "DOOR SCHEDULE\n105D-1\n105D-2\n105D-3\n105D-4\n101A\n102A\n103A\n3' - 0\"\n7' - 0\""
PLAN = "GYMNASIUM 105D\n105D-1\n105D-2\n105D-3\n101A\n102A\n103A\nSEE DOOR SCHEDULE"


def run(*texts, ocr=()):
    pages = {"A101": A101, "A500": A500, "A610": A610}
    chunks = [Chunk(f"c{i}", pages[s].id, t, None, ocr=i in ocr) for i, (s, t) in enumerate(texts)]
    return doors_not_on_plans(list(PAGES), chunks)[0]


def test_a_scheduled_door_no_plan_tags_is_found():
    found = run(("A610", SCHEDULE), ("A101", PLAN), ("A500", "105D-4 105D-3"))
    assert [f.facts["door"] for f in found] == ["105D-4"]
    f = found[0]
    assert f.check_type == "door_not_on_plan" and f.confidence == "medium"
    assert f.facts["siblings"] == ["105D-1", "105D-2", "105D-3"] and f.facts["elsewhere"] == ["A500"]
    assert [e["sheetNumber"] for e in f.evidence] == ["A610", "A101"]
    assert "A500" in f.question and "A101" in f.question


def test_a_door_tagged_on_a_plan_or_read_there_by_ocr_is_shown():
    assert run(("A610", SCHEDULE), ("A101", PLAN + "\n105D-4")) == []
    assert run(("A610", SCHEDULE), ("A101", PLAN), ("A101", "105D-4"), ocr=(2,)) == []


def test_needs_another_door_of_the_room_on_a_plan():
    # 201A's room has no door tagged on any plan: that floor's plan may not be uploaded.
    assert run(("A610", SCHEDULE + "\n201A"), ("A101", PLAN + "\n105D-4")) == []


def test_needs_plans_that_tag_doors():
    assert run(("A610", SCHEDULE), ("A101", "GYMNASIUM 105D\n105D-1")) == []


def test_see_door_schedule_does_not_make_a_schedule_page():
    assert run(("A610", "DOOR TYPES"), ("A101", PLAN), ("A500", "SEE DOOR SCHEDULE 105D-4")) == []


def test_an_ocr_schedule_row_never_raises():
    assert run(("A610", SCHEDULE.replace("\n105D-4", "")), ("A610", "105D-4"), ("A101", PLAN), ocr=(1,)) == []


def test_quantities_and_sheet_numbers_are_not_doors():
    sched = SCHEDULE + "\n1200SF\nA101A"
    pages = list(PAGES) + [Page("p4", "d1", 4, 4, "A101A", sheet_kind="plan")]
    chunks = [Chunk("c0", "p3", sched, None), Chunk("c1", "p1", PLAN + "\n105D-4 1200 A101", None)]
    assert doors_not_on_plans(pages, chunks)[0] == []


def test_a_quoted_schedule_title_after_see_is_a_pointer():
    """9361: SEE "DOOR SCHEDULE - PHASE 1 / PHASE 2" ON A6000-1 made every plan a schedule page."""
    a102 = Page("p4", "d1", 4, 4, "A102", sheet_kind="plan")
    chunks = [Chunk("c0", A610.id, SCHEDULE, None), Chunk("c1", A101.id, PLAN + "\n1187-01", None),
              Chunk("c2", a102.id, 'SEE "DOOR SCHEDULE - PHASE 1" ON A6000\nKEYNOTES\n1187-01 BENCH\n1187-02 BOLLARD', None)]
    assert [f.facts["door"] for f in doors_not_on_plans([*PAGES, a102], chunks)[0]] == ["105D-4"]


def test_a_door_tagged_on_a_sheet_of_no_known_kind_is_not_raised():
    """Madison 8595 A404 ANCILLARY BUILDING mixes elevations with the enlarged plan that tags the door."""
    a404 = Page("p4", "d1", 4, 4, "A404", sheet_kind="other")
    chunks = [Chunk("a", "p3", SCHEDULE, None), Chunk("b", "p1", PLAN, None), Chunk("c", "p4", "105D-4", None)]
    assert doors_not_on_plans(list(PAGES) + [a404], chunks)[0] == []
