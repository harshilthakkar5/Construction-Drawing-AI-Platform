"""Piers a little off their grid line, and pier tops above their grade beam (pier_geometry.py)."""
import math
import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pier_geometry as g  # noqa: E402

PPF = 9.0  # 1/8" = 1'-0"


def _dashed_ring(page, cx, cy, r, pieces=40):
    """A ring drawn the way S-101A draws a pier: many short straight pieces."""
    for i in range(pieces):
        if i % 4 == 3:
            continue  # the dashes' gaps
        a, b = 2 * math.pi * i / pieces, 2 * math.pi * (i + 1) / pieces
        page.draw_line((cx + r * math.cos(a), cy + r * math.sin(a)), (cx + r * math.cos(b), cy + r * math.sin(b)))


def _line(text, x, y, run="h"):
    w = 8 * len(text)
    rect = fitz.Rect(x, y, x + w, y + 10) if run == "h" else fitz.Rect(x, y, x + 10, y + w)
    return (text, rect, run)


def test_rings_are_found_and_a_ring_with_a_word_inside_is_not_a_pier():
    doc = fitz.open()
    page = doc.new_page(width=800, height=600)
    _dashed_ring(page, 200, 300, 9)  # 24" at 1/8"
    page.draw_circle((500, 300), 18)  # 48", drawn as curves
    _dashed_ring(page, 650, 300, 18)  # a section symbol: same size, with its number inside
    page.insert_text((645, 303), "1", fontsize=8)
    found = sorted(g.pier_rings(page, PPF))
    assert [(round(x), round(y), dia) for x, y, dia in found] == [(200, 300, 24), (500, 300, 48)]


def test_the_target_beside_an_elevation_is_not_a_pier():
    """VA Gainesville SB-101's "T/ PILE CAP EL. 83'-2 3/4\"" symbol: a ring with two quarters filled."""
    page = fitz.open().new_page(width=800, height=600)
    page.draw_circle((200, 300), 9)
    for box in ((191, 300, 200, 309), (200, 291, 209, 300)):
        page.draw_rect(fitz.Rect(box), color=None, fill=(0, 0, 0))
    page.draw_circle((500, 300), 9)
    page.draw_rect(fitz.Rect(497, 297, 503, 303), color=None, fill=(0, 0, 0))  # a column on its pier
    assert [round(x) for x, _, _ in g.pier_rings(page, PPF)] == [500]


def test_ring_centres_need_most_of_the_circle():
    r = 9.0
    arc = [(100 + r * math.cos(a), 100 + r * math.sin(a), -math.sin(a), math.cos(a))
           for a in (i * math.pi / 30 for i in range(20))]  # a third of a circle
    assert g.ring_centres(arc, r) == []
    full = [(100 + r * math.cos(a), 100 + r * math.sin(a), -math.sin(a), math.cos(a))
            for a in (i * math.pi / 15 for i in range(30))]
    [(x, y, _)] = g.ring_centres(full, r)
    assert (round(x), round(y)) == (100, 100)


def test_a_hatch_and_a_dashed_square_are_not_rings():
    """Grand Island S202's floor grating and State Center S101's gravel and dashed footings read as piers."""
    r = 13.5
    gravel = [(60 + x * 0.7, 60 + y * 0.7, math.cos(x * 1.7 + y * 2.9), math.sin(x * 1.7 + y * 2.9)) for x in range(80) for y in range(80)]
    assert g.ring_centres(gravel, r) == []
    side = [t * r / 12 for t in range(-12, 13)]
    square = [(100 + t, 100 + s * r, 1.0, 0.0) for t in side for s in (1, -1)] + [(100 + s * r, 100 + t, 0.0, 1.0) for t in side for s in (1, -1)]
    stones = [q for q in gravel if math.hypot(q[0] - 100, q[1] - 100) < 1.5 * r][::7]
    assert g.ring_centres(square + stones, r) == []


def test_a_pier_a_few_inches_off_its_line_with_no_dimension_is_found():
    cols, rows = {"3": 1393.6, "2": 1706.2}, {"C": 785.7, "D": 1034.5}
    at = (1443.0, 1038.3)  # S-101A: 3.8pt = 5" below grid D
    horizontal_dims = [_line("5'-9\"", 1380, 1000), _line("1'-6\"", 1410, 1020)]
    [(axis, label, inches)] = g.off_grid(at, PPF, cols, rows, horizontal_dims)
    assert (axis, label, round(inches)) == ("row", "D", 5)


def test_a_length_written_along_the_offset_or_an_offset_out_of_range_says_nothing():
    cols, rows = {"5": 878.8}, {"A": 265.6}
    at = (867.4, 300.0)  # 15" off column 5: placed by something else
    assert g.off_grid(at, PPF, cols, {}, []) == []
    at = (873.0, 265.6)  # 7" off column 5, with a 7" dimension written across the plan beside it
    assert g.off_grid(at, PPF, cols, rows, [_line("7\"", 860, 240)]) == []
    # an elevation tag is not a dimension, and a vertical string does not measure across
    assert g.off_grid(at, PPF, cols, rows, [_line("93'-3\"", 860, 240), _line("7\"", 860, 240, "v")]) == \
        [("column", "5", g.off_grid(at, PPF, cols, rows, [])[0][2])]


def test_elevations_and_the_beam_rule():
    assert g.elevation_inches("93'-3\"") == 1119
    assert g.elevation_inches("92' - 6\"") == 1110
    assert g.elevation_inches("4 1/2\"") is None
    assert g.fmt_inches(1119) == "93'-3\""
    assert g.above_beam(1119, [1110]) == 1110  # S-101A: 93'-3" over B/GB 92'-6"
    assert g.above_beam(1125, [1125]) is None  # top = bottom of beam: the sheet's own rule
    assert g.above_beam(1119, [1125, 1110]) == 1110  # at a step, above the lower side
    assert g.above_beam(1100, [1110]) is None  # below the beam: a pier may stop short (a pedestal)
    assert g.above_beam(1119, []) is None


def test_pier_tops_read_a_mark_over_an_elevation():
    lines = [_line("DP24B-8'", 893, 278), _line("93'-3\"", 902, 292), _line("B/GB= 92' - 6\"", 890, 229),
             _line("92' - 6\"", 893, 245)]  # an elevation under a beam note is not a pier tag
    assert [(m, t) for m, t, _ in g.pier_tops(lines)] == [("DP24B-8'", 1119)]


def test_beam_note_leader_lands_on_its_dot():
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    page.insert_text((300, 110), "B/GB= 92' - 6\"", fontsize=10)
    page.draw_line((291, 106), (260, 150))
    page.draw_circle((260, 150), 2.2, color=(0, 0, 0), fill=(0, 0, 0))
    [(value, text, (x, y))] = g.beam_landings(page, g.text_lines(page))
    assert value == 1110 and text.startswith("B/GB=") and (round(x), round(y)) == (260, 150)


def test_a_grid_line_drawn_at_a_slant_places_nothing():
    """VA San Diego SF101B-C: the building is turned on the sheet, so a bubble's place says nothing about
    where its line runs at the pier."""
    page = fitz.open().new_page(width=800, height=600)
    page.draw_line((300, 100), (300, 380))   # line 5, straight, stopping 20pt short of the pier
    page.draw_line((500, 100), (560, 500))   # line 6, at a slant
    straight = g.straight_lines(page)
    assert g.line_beside((304, 400), "column", 300, straight)
    assert not g.line_beside((504, 400), "column", 500, straight)
    assert not g.line_beside((304, 400), "row", 400, straight)
