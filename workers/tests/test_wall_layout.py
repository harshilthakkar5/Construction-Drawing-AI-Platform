"""wall_layout: a wall with a doorway on the structural plan that the architect's
plan does not draw (Madison 9782 Parks S100 / A101, across LOCKERS 103)."""

import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import wall_layout as wl  # noqa: E402
from rfi_checks import Page  # noqa: E402

FT = 9.0        # 1/8" = 1'-0"
THICK = FT * 8 / 12
# Rooms off one long wall, each cross wall at its own place, so the sheets line up one way only.
CROSS = [8, 19, 33, 44, 58, 71, 80, 97]


def _wall(page, x0, y0, x1, y1, width=1.3, colour=(0, 0, 0)):
    page.draw_rect(fitz.Rect(x0, y0, x1, y1), color=colour, width=width)


def _sheet(extra=(), dx=0.0, dy=0.0, casework=False):
    """Two long walls 20 ft apart joined by cross walls; `extra`: (x ft, from ft,
    to ft) lengths of wall between them."""
    doc = fitz.open()
    page = doc.new_page(width=1400, height=700)
    page.insert_text((700, 680), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    x, y = 150 + dx, 200 + dy
    _wall(page, x, y - THICK, x + 110 * FT, y)
    _wall(page, x, y + 20 * FT, x + 110 * FT, y + 20 * FT + THICK)
    for i, at in enumerate(CROSS):
        _wall(page, x + at * FT, y, x + at * FT + THICK, y + (20 if i % 2 else 8 + i) * FT)
    for at, a, b in extra:
        _wall(page, x + at * FT, y + a * FT, x + at * FT + THICK, y + b * FT)
    if casework:
        _wall(page, x + 50 * FT, y, x + 50 * FT + THICK, y + 20 * FT, width=0.25)
    return doc


DOORWAY = [(50, 0, 5), (50, 11, 20)]


def _found(struct, arch, *more, regions=("FOUNDATION PLAN", "FLOOR PLAN", "FLOOR PLAN")):
    docs = [struct, arch, *more]
    rows = [Page(str(i), f"d{i}", 1, i + 1, f"{'A' if i else 'S'}10{i}", regions[i],
                 "architectural" if i else "structural", sheet_kind="plan") for i in range(len(docs))]
    return wl.findings(rows[:2], [], lambda d, n: docs[int(d[1:])][0], every=rows)[0]


def test_a_wall_with_a_doorway_the_architect_leaves_out_is_found():
    f, = _found(_sheet(DOORWAY), _sheet(dx=60, dy=33, casework=True))  # thin lockers are no wall
    assert "about 8\" thick" in f.question and "about 6'-0\" wide" in f.question and "A101 draws no wall there" in f.question
    s, a = (e["bbox"] for e in f.evidence)
    assert s["x"] < 150 + 50 * FT < s["x"] + s["width"] and abs(a["x"] - s["x"] - 60) <= 3 and abs(a["y"] - s["y"] - 33) <= 3


def test_nothing_is_said_when_it_cannot_be_known():
    struct = _sheet(DOORWAY)
    assert _found(struct, _sheet(DOORWAY, dx=60)) == []                    # both draw it
    assert _found(struct, _sheet(dx=60), _sheet(DOORWAY, dx=9)) == []      # another architectural plan draws it
    assert _found(_sheet([(50, 0, 5)]), _sheet(dx=60)) == []               # one length alone: a pilaster
    assert _found(_sheet([(50, 0, 20)]), _sheet(dx=60)) == []              # a foundation wall under an opening
    assert _found(struct, _sheet(dx=60), regions=("LEVEL 2 PLAN", "LEVEL 3 PLAN")) == []


def test_sheets_that_do_not_line_up_say_nothing():
    other = fitz.open()
    other.new_page(width=1400, height=700).insert_text((700, 680), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    for i in range(12):
        _wall(other[0], 200 + 90 * i, 100, 200 + 90 * i + THICK, 400)
    assert _found(_sheet(DOORWAY), other) == []
