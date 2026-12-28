"""footing_removal: the slab strip a demolition plan removes for a new footing,
narrower than the footing (Madison 9782 Parks, AD101 against S100)."""

import sys
from pathlib import Path

import fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import footing_removal as fr  # noqa: E402
import wall_layout  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

FT = 9.0  # 1/8" = 1'-0"
MOVE = (30, -20)  # structure's drawing sits elsewhere on its sheet


def _dash(page, p, q, width):
    p, q = fitz.Point(p), fitz.Point(q)
    n = int(abs(q - p) / 10)
    for i in range(n):
        page.draw_line(p + (q - p) * (i / n), p + (q - p) * ((i + 0.6) / n), width=width)


def _sheet(kind, bands, numbers="1234", hatch=True):
    """bands: (centre x, width ft) of vertical strips or footings."""
    dx, dy = MOVE if kind == "S" else (0, 0)
    page = fitz.open().new_page(width=1000, height=900)
    page.insert_text((500, 880), "FOUNDATION PLAN" if kind == "S" else "FIRST FLOOR PLAN", fontsize=8)
    page.insert_text((500, 892), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    for i, c in enumerate(numbers):
        x = 200 + 180 * i + dx
        page.draw_circle((x, 60 + dy), 14)
        page.insert_text((x - 3, 64 + dy), c, fontsize=10)
    for j, r in enumerate("ABC"):
        y = 200 + 200 * j + dy
        page.draw_circle((60 + dx, y), 14)
        page.insert_text((57 + dx, y + 4), r, fontsize=10)
    if kind != "D":  # walls of many lengths, to line the two plans up by
        for k in range(8):
            y, x, long = 180 + 57 * k + dy, 230 + 40 * (k % 3) + dx, 60 + 23 * k
            page.draw_rect(fitz.Rect(x, y, x + long, y + 9), width=1)
            page.draw_rect(fitz.Rect(x + 300, y + 20, x + 309, y + 20 + 45 + 11 * k), width=1)
    for centre, wide in bands:
        x0, x1 = centre + dx - wide * FT / 2, centre + dx + wide * FT / 2
        for x in (x0, x1):
            _dash(page, (x, 250 + dy), (x, 550 + dy), 0.9)
        if kind == "D" and hatch:
            for y in range(255, 540, 9):
                page.draw_line((x0, y), (x1, y + x1 - x0), width=0.2)
    return page


def _found(footings, strips, hatch=True, floor_plan=True):
    # structure numbers its grid one line off: names would land a bay out
    sheets = {1: _sheet("D", strips, hatch=hatch), 2: _sheet("A", []), 3: _sheet("S", footings, numbers="2345")}
    pages = [Page("d", "x", 1, 1, None, "AD101", "architectural", sheet_kind="plan"),
             Page("a", "x", 2, 2, "A101", "A101", "architectural", sheet_kind="plan"),
             Page("s", "x", 3, 3, "S100", "S100", "structural", sheet_kind="plan")]
    if not floor_plan:
        pages.pop(1)
    chunks = [Chunk("c", "d", "FIRST FLOOR DEMOLITION PLAN\nREMOVE PORTION OF CONCRETE SLAB FOR NEW WORK", None)]
    return fr.findings(pages[-1:], chunks, lambda d, n: sheets[n], every=pages)


def test_the_test_sheets_line_up_by_their_walls():
    a, s = (wall_layout.walls_of(wall_layout._lines(_sheet(k, [])), FT) for k in "AS")
    assert wall_layout.shift(a, s, FT) == pytest.approx(MOVE, abs=3)


def test_a_strip_narrower_than_its_footing_is_found():
    (f,), notes = _found([(300, 4), (480, 2)], [(300, 2 + 8 / 12), (480, 2 + 8 / 12)])
    assert notes == [] and f.facts["demolition"] == "AD101"
    assert len(f.facts["places"]) == 1 and "4'-0\" footing" in f.question and "2'-8\" removed" in f.question
    box = f.evidence[0]["bbox"]
    assert box["x"] < 300 + MOVE[0] < box["x"] + box["width"]


def test_nothing_is_said_when_the_strip_is_wide_enough_or_cannot_be_placed():
    assert _found([(300, 4)], [(300, 4.5)]) == ([], [])                   # working room
    assert _found([(300, 4)], [(420, 2.67)]) == ([], [])                  # another place
    assert _found([(300, 4)], [(300, 2.67)], hatch=False) == ([], [])     # not a removal
    assert _found([(300, 4)], [(300, 2.67)], floor_plan=False) == ([], [])  # nothing lines the sheets up


def test_a_wider_strip_on_the_same_line_answers_a_narrow_one():
    """What the fast lookup must keep: the widest strip on a footing's centre line is what is removed."""
    ppf = 9.0
    footing = (0, 100.0, 136.0, 0.0, 200.0)                                    # 4'-0"
    small, wide = (0, 106.0, 130.0, 0.0, 200.0), (0, 95.0, 141.0, 0.0, 200.0)  # 2'-8", 5'-1"
    elsewhere = (0, 300.0, 324.0, 0.0, 200.0)
    assert fr.narrow([footing], [small, elsewhere], ppf) == [(footing, small)]
    assert fr.narrow([footing], [small, wide], ppf) == []
    assert fr.narrow([footing], [elsewhere], ppf) == []
