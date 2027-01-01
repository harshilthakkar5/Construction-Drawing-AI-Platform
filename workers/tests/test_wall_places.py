"""wall_places: one wall dimensioned from the same grid line at two distances
(VA Salem ICU S100 5'-9 1/2" from Q, AE901 6'-8 5/8")."""

import sys
from pathlib import Path

import fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import wall_places as wp  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402


def _sheet(ft, off_in, printed, scale, rotate=0, thick=8, brick=False, extra=None, along=(2, 14)):
    """A stair wall `off_in` inches right of grid Q, dimensioned `printed` from it. Grids Q, R up the
    top and 14, 15 down the side; `ft` points a foot."""
    doc = fitz.open()
    page = doc.new_page(width=1000, height=800)
    x0, y0 = 200, 200
    for label, x in (("Q", x0), ("R", x0 + 22.5 * ft)):
        page.draw_circle((x, 60), 13)
        page.insert_text((x - 4, 64), label, fontsize=11)
    for label, y in (("14", y0), ("15", y0 + 16 * ft)):
        page.draw_circle((60, y), 13)
        page.insert_text((54, y + 4), label, fontsize=11)

    def wall(inches, t):
        x = x0 + inches / 12 * ft
        page.draw_rect(fitz.Rect(x, y0 + along[0] * ft, x + t / 12 * ft, y0 + along[1] * ft), width=1.2)
        return x

    x = wall(off_in, thick)
    if brick:
        wall(off_in - 8.5, 8.5)
    if extra is not None:
        wall(extra, thick)
    w = fitz.get_text_length(printed, fontsize=7)
    page.insert_text(((x0 + x) / 2 - w / 2, y0 + 15 * ft), printed, fontsize=7)
    page.insert_text((600, 780), f'SCALE: {scale} = 1\'-0"', fontsize=8)
    page.set_rotation(rotate)
    return doc


def _found(struct, arch, *more, said="FOUNDATION PLAN"):
    docs = [struct, arch, *(d for _, d in more)]
    kinds = ["structural", "architectural", *(k for k, _ in more)]
    rows = [Page(str(i), f"d{i}", 1, i + 1, f"{k[0].upper()}10{i}", None, k, sheet_kind="plan") for i, k in enumerate(kinds)]
    return wp.findings(rows[:2], [Chunk("c", "0", said, {})], lambda d, n: docs[int(d[1:])][0], every=rows)[0]


S = (9, 69.5, "5' - 9 1/2\"", '1/8"')
A = (18, 80.625, "6'-8 5/8\"", '1/4"')


@pytest.mark.parametrize("rotate", (0, 90))
def test_a_wall_dimensioned_at_two_places_is_found_across_scales(rotate):
    f, = _found(_sheet(*S, rotate=rotate), _sheet(*A, rotate=rotate, brick=True))
    assert f.subject == "Wall 5'-9 1/2\" from grid Q on S100, 6'-8 5/8\" on A101"
    assert "about 11\" further from that line" in f.question
    s, a = f.evidence
    # From the grid line to the wall, at the dimension, in the page's own unrotated frame.
    assert s["bbox"]["x"] < 200 and s["bbox"]["x"] + s["bbox"]["width"] > 252
    assert s["bbox"]["y"] < 200 + 15 * 9 < s["bbox"]["y"] + s["bbox"]["height"]


def test_walls_that_agree_or_are_two_walls_are_left_alone():
    s, a = _sheet(*S), _sheet(*A)
    assert not _found(s, _sheet(18, 69.5, "5'-9 1/2\"", '1/4"'))
    assert not _found(s, _sheet(18, 71, "5'-11\"", '1/4"'))                      # rounding
    assert not _found(s, _sheet(*A, thick=12))                                    # another kind of wall
    assert not _found(s, _sheet(*A, extra=69.5))                                  # the architect has both
    assert not _found(s, a, ("architectural", _sheet(18, 69.5, "5'-9 1/2\"", '1/4"')))  # another plan agrees
    assert not _found(s, a, ("structural", _sheet(9, 80.625, "6'-8 5/8\"", '1/8"')))    # so does structure's own
    assert not _found(s, _sheet(*A, along=(20, 30)))                              # further along the grid line


def test_a_length_that_is_not_drawn_true_places_no_wall():
    assert not _found(_sheet(9, 69.5, "7' - 2\"", '1/8"'), _sheet(*A))


def test_a_framing_plan_is_not_read():
    assert not _found(_sheet(*S), _sheet(*A), said="ROOF FRAMING PLAN")


def test_a_bay_between_two_grid_lines_places_no_wall():
    bay = _sheet(9, 22.5 * 12, "22' - 6\"", '1/8"')
    page = bay[0]
    sheet = wp._read(page)
    assert sheet and not sheet["placed"]


def test_a_bubble_pushed_aside_is_read_where_its_leader_lands():
    """8027's 8.1 stands 40pt off its line: read where it is printed, the bay to it is a length to a wall."""
    import grid

    page = _sheet(9, 22.5 * 12, "22' - 6\"", '1/8"')[0]
    page.draw_circle((330, 60), 13)
    page.insert_text((323, 64), "Q.5", fontsize=8)
    for a, b in (((330, 73), (330, 83)), ((330, 83), (312, 101)), ((312, 101), (312, 700))):
        page.draw_line(a, b)
    at = {b[0]: b[1:] for b in grid.single_bubbles(page)}
    assert at["Q.5"][0] == pytest.approx(312, abs=0.5) and at["Q"][0] == pytest.approx(200, abs=0.5)
