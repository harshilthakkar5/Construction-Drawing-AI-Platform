"""Three checks built from bidder questions the app had missed: trench_drains (Madison 9782 Ops,
Add. 5 Q11), floor_finishes (9782 Ops, Add. 2 Q21) and existing_walls (9502, Add. 3 Q33)."""

import os
import sys

import fitz
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import existing_walls as ew  # noqa: E402
import floor_finishes as ff  # noqa: E402
import trench_drains as td  # noqa: E402
from classify import _rules_match  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402


def _page(pid, n, sheet, discipline, **kw):
    fields = dict(id=pid, document_id="d", page_number=n, combined_page_number=n, sheet_number=sheet,
                  discipline=discipline, region_text=sheet, sheet_kind="plan")
    fields.update(kw)
    return Page(**{k: v for k, v in fields.items() if k in Page.__dataclass_fields__})


def _chunk(p, text):
    fields = dict(id="c" + p.id, page_id=p.id, document_id=p.document_id, page_number=p.page_number, text=text, bbox=None,
                  identifiers=[], ocr=False)
    fields.update({k: getattr(p, k) for k in ("combined_page_number", "sheet_number", "discipline") if hasattr(p, k)})
    return Chunk(**{k: v for k, v in fields.items() if k in Chunk.__dataclass_fields__})


# --- trench drains -----------------------------------------------------------

def _plan(doc, scale, title, trench=False, single=False, tag=None):
    """A 4 x 3 grid at `scale` pt a foot, with a 40 ft channel 6 in. wide, or only its slope line."""
    page = doc.new_page(width=1100, height=850)
    page.insert_text((60, 830), title)
    page.insert_text((400, 830), {9.0: '1/8" = 1\'-0"', 6.75: '3/32" = 1\'-0"'}[scale])
    at = lambda x, y: (100 + x * scale, 120 + y * scale)
    for i, x in enumerate((0, 25, 50, 75)):
        page.draw_line(at(x, -4), at(x, 60))
        page.draw_circle((at(x, 0)[0], 60), 12)
        page.insert_text((at(x, 0)[0] - 3, 64), str(i + 1), fontsize=10)
    for i, y in enumerate((0, 25, 60)):
        page.draw_line(at(-4, y), at(75, y))
        page.draw_circle((40, at(0, y)[1]), 12)
        page.insert_text((37, at(0, y)[1] + 4), "ABC"[i], fontsize=10)
    if trench:
        page.draw_rect(fitz.Rect(*at(10, 40), *at(50, 40.5)))
    if single:
        page.draw_line(at(10, 40.25), at(50, 40.25))
    if tag:
        page.insert_text(at(28, 42.5), tag, fontsize=8)
    return page


def _drains(struct, arch, tag='4"TD-1', said="FOUNDATION PLAN"):
    doc = fitz.open()
    _plan(doc, 9.0, "FLOOR PLAN", trench=True, tag=tag)
    _plan(doc, 6.75, "FOUNDATION PLAN", **struct)
    _plan(doc, 6.75, "FIRST FLOOR PLAN", **arch)
    pages = [_page("p", 1, "P101", "plumbing"), _page("s", 2, "S101", "structural"), _page("a", 3, "A101", "architectural")]
    chunks = [_chunk(pages[0], "FLOOR PLAN " + tag), _chunk(pages[1], said), _chunk(pages[2], "FIRST FLOOR PLAN")]
    return td.findings(pages, chunks, lambda d, n: doc[n - 1])


def test_a_trench_drain_on_the_plumbing_plan_alone_is_asked_about():
    # A lone valley line where the trench goes is a slope, not a trench: A101B draws exactly that.
    found, notes = _drains({}, {"single": True})
    assert notes == [] and len(found) == 1
    f = found[0]
    assert f.check_type == "trench_drain_missing" and f.confidence == "medium"
    assert "P101 draws 1 run of trench drain TD-1" in f.question and "S101 and A101 draw no trench there" in f.question
    where = {e["sheetNumber"]: e for e in f.evidence}
    assert where["P101"]["role"] == "context" and where["S101"]["role"] == "finding"
    # On the structural sheet the box is where the trench would be, at that sheet's scale.
    box = where["S101"]["bbox"]
    assert box["x"] < 100 + 10 * 6.75 < 100 + 50 * 6.75 < box["x"] + box["width"]
    assert box["y"] < 120 + 40.25 * 6.75 < box["y"] + box["height"]


@pytest.mark.parametrize("struct, arch, tag, said", [
    ({"trench": True}, {}, '4"TD-1', "FOUNDATION PLAN"),                         # structure draws it
    ({}, {"trench": True}, '4"TD-1', "FOUNDATION PLAN"),                         # the architect does
    ({}, {}, '4"TD (E)', "FOUNDATION PLAN"),                                     # existing
    ({}, {}, '4"TD-1', "FOUNDATION PLAN\nTRENCH DRAIN, COORDINATE WITH PLUMBING"),  # 8027 S101's keynote
])
def test_a_trench_another_plan_answers_is_left_alone(struct, arch, tag, said):
    assert _drains(struct, arch, tag, said)[0] == []


def test_a_shower_channel_is_not_a_trench():
    lines = td.long_lines([(0, 0, 45, 0), (0, 4, 45, 4)], 9.0, 1.0)  # 5 ft
    assert td.drains([("TD-1", 20, 10)], lines, 9.0) == []


# --- concrete floor finishes ---------------------------------------------------

LISTED = {"153": {"CONC-3"}, "159": {"CONC-4"}, "155": {"ERF-1"}, "161": {"CONC-2"}}


def test_the_plans_finish_that_no_room_it_can_see_is_scheduled_with():
    wall = [(100, 0, 100, 40), (100, 60, 100, 200)]  # a door at y 40-60
    codes = [("CONC-4", 70, 50), ("CONC-2", 130, 50)]
    rooms = [("159", 60, 150), ("153", 160, 150)]
    assert ff.disagreements(codes, rooms, wall, LISTED, 6.75) == [("153", "CONC-2", (130, 50))]
    # Agreement, a wall between, and one code with no transition say nothing.
    assert ff.disagreements([("CONC-4", 70, 50), ("CONC-3", 130, 50)], rooms, wall, LISTED, 6.75) == []
    assert ff.disagreements(codes, rooms, wall + [(110, 100, 300, 100)], LISTED, 6.75) == []
    assert ff.disagreements(codes[1:], rooms, wall, LISTED, 6.75) == []


def test_a_room_number_printed_outside_its_door_is_not_a_conflict():
    # AI101: the toilet's number 155 stands in the corridor, on the CONC-2 side of its own door.
    codes = [("ERF-1", 100, 20), ("CONC-2", 100, 80)]
    assert ff.disagreements(codes, [("155", 100, 120)], [], LISTED, 6.75) == []


def test_a_room_finish_schedules_floor_column_is_read():
    words = [(10, 10, 60, 20, "NUMBER"), (80, 10, 110, 20, "ROOM"), (115, 10, 145, 20, "NAME"), (200, 10, 235, 20, "FLOOR"),
             (260, 10, 290, 20, "BASE"), (20, 30, 40, 40, "153"), (80, 30, 110, 40, "ALCOVE"), (200, 30, 235, 40, "CONC-3"),
             (260, 30, 285, 40, "RB-1"), (20, 50, 40, 60, "154"), (80, 50, 110, 60, "WASH")]
    assert {r: v[0] for r, v in ff.rows_of(words).items()} == {"153": {"CONC-3"}}


def test_a_finish_plan_out_of_scope_still_carries_its_concrete_finish():
    from types import SimpleNamespace as N

    import rfi_review

    ev = [{"documentId": "d", "pageNumber": 1}]
    kept, left = rfi_review.without_out_of_scope_sheets(
        [N(check_type="floor_finish_conflict", evidence=ev), N(check_type="missing_detail", evidence=ev)], {("d", 1): "interiors"})
    assert [f.check_type for f in kept] == ["floor_finish_conflict"] and left == 1


# --- a wall both existing and new -----------------------------------------------

LEADER = [((55, 5), (65, 5)), ((65, 5), (80, 30))]  # a stub, then a diagonal onto the wall
MARK = (60, 45, 80, 55, "W24")


def test_an_existing_label_on_a_wall_with_a_new_footings_mark():
    found = ew.flagged([("EXISTING", (0, 0, 50, 10))], [MARK], LEADER, {"W24"}, 9.0)
    assert [(t, m) for t, _, m, _ in found] == [("EXISTING", "W24")]
    assert ew.flagged([("EXISTING", (0, 0, 50, 10)), ("WALL", (0, 11, 45, 21))], [MARK], LEADER, {"W24"}, 9.0)


@pytest.mark.parametrize("lines, marks", [
    ([("NEW OPENING IN EXISTING WALL", (0, 0, 50, 10))], {"W24"}),               # says what is new
    ([("EXISTING", (0, 0, 50, 10)), ("EX TF", (60, 20, 75, 28))], {"W24"}),      # described as existing
    ([("EXISTING", (0, 0, 50, 10))], {"W30"}),                                   # not a scheduled footing
    ([("EXISTING", (0, 0, 50, 10)), ("FOOTING", (0, 11, 45, 21))], {"W24"}),     # State Center S101: the footing's label
    ([("EXISTING", (0, 100, 50, 110))], {"W24"}),                                # its leader is not there
])
def test_an_existing_wall_that_is_clear_is_left_alone(lines, marks):
    assert ew.flagged(lines, [MARK], LEADER, marks, 9.0) == []


def test_a_zone_drawn_on_two_sheets_has_a_sheet_number():
    assert _rules_match("P101B1").group(0) == "P101B1"
    assert _rules_match("S2.33-B-PT").group(0) == "S2.33-B-PT" and _rules_match("S101P").group(0) == "S101P"


def test_a_flatwork_plan_is_a_slab_plan_and_a_shower_drain_no_trench():
    # 7528: S-111A FLATWORK PLAN draws the trenches; TD-2 is a 30" shower channel.
    assert td._ON_GRADE.search("FLATWORK PLAN AREA A")
    row = "TD-1 TRENCH DRAIN INTEGRAL WITH FLOOR\nTD-2 TRENCH DRAIN ZURN 30\" LONG, LINEAR SHOWER DRAIN"
    assert td.re.search("TD-2" + td._SHOWER, row)
    assert not td.re.search("TD-1" + td._SHOWER, row)
