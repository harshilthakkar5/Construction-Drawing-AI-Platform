"""section_cuts: a foundation wall run with no section cut through it, on a
plan that cuts most of its walls (Warner Park 9502 bidder Q35/Q36: S200's
walls along column line 1 between EH and EK, and along EK)."""

import math
import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import section_cuts  # noqa: E402
from rfi_checks import Page  # noqa: E402

PPF = 9.0  # 1/8" = 1'-0"


def test_two_lines_a_wall_apart_make_one_run_and_a_filled_bar_none():
    a = ((100.0, 100.0), (460.0, 100.0))
    b = ((100.0, 106.0), (460.0, 106.0))  # 8" apart at 1/8"
    far = ((100.0, 140.0), (460.0, 140.0))  # 4'-0" apart: two things, not a wall
    pieces = section_cuts.wall_pieces([a, b, far], PPF, lambda seg: False)
    assert len(pieces) == 1 and abs(pieces[0][0][1] - 103) < 0.01
    assert section_cuts.wall_pieces([a, b], PPF, lambda seg: True) == []
    # the two halves of a wall broken by a note are one run
    runs = section_cuts.runs_of([((100.0, 103.0), (250.0, 103.0)), ((260.0, 103.0), (460.0, 103.0))], PPF)
    assert len(runs) == 1 and math.dist(*runs[0]) == 360


def test_a_wall_ending_against_a_run_splits_it():
    long_run = ((0.0, 0.0), (400.0, 0.0))
    tee = ((200.0, 0.0), (200.0, 200.0))
    pieces = section_cuts.split_at_joins([long_run, tee], PPF)
    assert sorted(round(math.dist(*p)) for p in pieces) == [200, 200, 200]


def test_only_the_odd_one_out_is_reported():
    runs = [((0.0, y), (360.0, y)) for y in (0.0, 120.0, 240.0, 360.0, 480.0)]
    cut_four = [(180.0, y - 30) for y in (0.0, 120.0, 240.0, 360.0)]
    missing, total = section_cuts.uncut(runs, cut_four, PPF)
    assert total == 5 and missing == [runs[4]]
    # a plan that cuts two of five walls relies on typical sections: nothing to report
    assert section_cuts.uncut(runs, cut_four[:2] + [(900.0, 900.0)], PPF)[0] == []
    # short returns do not count
    assert section_cuts.uncut([((0.0, 0.0), (90.0, 0.0))] * 5, cut_four, PPF) == ([], 0)


def test_a_typical_section_speaks_for_the_same_straight_wall():
    cut, beyond_door, other = ((0.0, 0.0), (200.0, 0.0)), ((230.0, 1.0), (400.0, 1.0)), ((0.0, 90.0), (400.0, 90.0))
    runs = [cut, beyond_door, other]
    assert section_cuts.typical_on_line(beyond_door, runs, [(100.0, -30.0)], PPF)
    assert not section_cuts.typical_on_line(beyond_door, runs, [], PPF)          # the section is not marked TYP
    met = ((200.0, 0.0), (400.0, 0.0))                                          # split where another wall meets it
    assert not section_cuts.typical_on_line(met, [cut, met], [(100.0, -30.0)], PPF)
    far = ((500.0, 0.0), (700.0, 0.0))                                          # collinear, 33 ft further on
    assert not section_cuts.typical_on_line(far, [cut, far], [(100.0, -30.0)], PPF)
    assert not section_cuts.typical_on_line(other, runs, [(100.0, -30.0)], PPF)  # another wall


def _plan(*, symbols=(0, 1, 2, 3), existing=False):
    doc = fitz.open()
    page = doc.new_page(width=1600, height=1100)
    page.insert_text((700, 1050), "FOUNDATION PLAN", fontsize=24)
    page.insert_text((700, 1070), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    for i, y in enumerate((150, 300, 450, 600, 750)):
        page.draw_line((200, y), (560, y), width=1)
        page.draw_line((200, y + 6), (560, y + 6), width=1)
        page.insert_text((380, y + 20), "W24", fontsize=8)
        if i in symbols:
            page.insert_text((376, y - 30), "1", fontsize=8)
            page.insert_text((370, y - 20), "S800", fontsize=8)
    if existing:
        page.insert_text((380, 745), "EXISTING", fontsize=8)
    pages = [Page("p1", "d1", 1, 1, "S200", sheet_kind="plan")]
    return pages, [], lambda doc_id, n: doc[n - 1]


def test_the_uncut_wall_on_a_plan_that_cuts_the_rest_is_found():
    found, notes = section_cuts.findings(*_plan())
    assert notes == [] and len(found) == 1
    f = found[0]
    assert f.check_type == "wall_without_section" and f.confidence == "low"
    assert f.facts == {"sheet": "S200", "mark": "W24", "lengthFt": 40, "cutRuns": 4, "runs": 5}
    box = f.evidence[0]["bbox"]
    assert box["y"] < 753 < box["y"] + box["height"] and box["x"] < 200 and box["x"] + box["width"] > 560
    assert "W24 wall" in f.question and "4 of the plan's 5" in f.question


def test_typical_sections_existing_walls_and_other_sheets_say_nothing():
    assert len(section_cuts.findings(*_plan(symbols=(0, 1, 2)))[0]) == 2  # 3 of 5 cut is still most
    assert section_cuts.findings(*_plan(symbols=(0, 1)))[0] == []  # 2 symbols: the plan relies on typical sections
    assert section_cuts.findings(*_plan(existing=True))[0] == []
    pages, chunks, open_page = _plan()
    detail = [Page("p1", "d1", 1, 1, "S200", sheet_kind="detail")]
    assert section_cuts.findings(detail, chunks, open_page)[0] == []


def test_a_schedules_ruled_row_is_not_a_wall():
    """Madison 9289 S101: the FOOTING SCHEDULE's rows are lines a wall's thickness apart at 3/16"."""
    row = ((100.0, 200.0), (600.0, 200.0))
    title = (300.0, 172.0, 380.0, 184.0, "SCHEDULE")
    cells = [(120.0, 194.0, 180.0, 206.0, "WF3-0"), (300.0, 194.0, 360.0, 206.0, "WIDE")]
    assert section_cuts.table_row(row, [title, *cells])
    assert not section_cuts.table_row(row, cells)  # a wall with words on it
    assert not section_cuts.table_row(row, [title])  # a wall under a schedule


def test_a_section_drawn_under_the_plan_and_the_frame_are_not_its_walls():
    """Gatesville SF-02: a basin's plan above its section, inside a drawn frame."""
    sheet = fitz.Rect(0, 0, 2448, 1584)
    titles = [("1", "FOUNDATION PLAN", fitz.Rect(281, 865, 658, 885)), ("2", "SECTION", fitz.Rect(281, 1450, 350, 1469)),
              (None, "FOUNDATION SECTION", fitz.Rect(281, 1436, 498, 1446))]
    assert section_cuts.off_plan(((624, 1311), (1815, 1321)), sheet, titles)
    assert section_cuts.off_plan(((107, 1566), (2412, 1566)), sheet, titles)
    assert not section_cuts.off_plan(((340, 230), (1830, 230)), sheet, titles)
    assert not section_cuts.off_plan(((340, 230), (1830, 230)), sheet, [("1", "FOUNDATION PLAN & SECTIONS", fitz.Rect(281, 865, 658, 885))])


def test_a_plan_drawn_in_areas_over_several_sheets_says_nothing():
    words = lambda text: [(0, 0, 1, 1, w) for w in text.split()]
    assert section_cuts.in_parts(words("FOR CONTINUATION SEE SHEET S-113"))  # Jennie Dean S-112
    assert section_cuts.in_parts(words("MATCH LINE - SEE S102"))
    assert not section_cuts.in_parts(words("FOUNDATION PLAN SEE SHEET S-113 FOR CONTINUOUS FOOTINGS"))
