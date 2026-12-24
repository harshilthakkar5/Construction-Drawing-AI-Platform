"""schedule_blanks: one cell of a schedule left blank where every other row
fills the column (Madison 9782 Ops S002, the LL4 row)."""

import sys
from pathlib import Path

import fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import rfi_checks  # noqa: E402
import rfi_review  # noqa: E402
import schedule_blanks as sb  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

XS, TOP, ROW = (100, 160, 260, 360, 460), 100, 24
ROWS = [["MARK", "SIZE", "LIVE LOAD", "REMARKS"]] + [[f"EP{i}", "1/2\" x 10\"", "-", "GALV"] for i in range(1, 7)]


def _found(change=None, merged=None, rotate=0):
    """change: {(row, col): text}; merged: a row whose last three cells are one.
    rotate: a /Rotate sheet, drawn as CAD exports are so it reads upright."""
    page = fitz.open().new_page(width=700, height=700)
    page.set_rotation(rotate)

    def at(x, y):
        return fitz.Point(x, y) * page.derotation_matrix

    page.insert_text(at(200, 85), "EMBED PLATE SCHEDULE", fontsize=10, rotate=rotate)
    for i, row in enumerate(ROWS):
        y = TOP + ROW * i
        page.draw_line(at(XS[0], y), at(XS[-1], y), width=0.5)
        for k, text in enumerate(row):
            if text := (change or {}).get((i, k), text):
                page.insert_text(at(XS[k] + 8, y + 16), text, fontsize=7, rotate=rotate)
        for k, x in enumerate(XS):
            if not (i == merged and 1 < k < len(XS) - 1):
                page.draw_line(at(x, y), at(x, y + ROW), width=0.5)
    page.draw_line(at(XS[0], TOP + ROW * len(ROWS)), at(XS[-1], TOP + ROW * len(ROWS)), width=0.5)
    rows = [Page("p", "d", 1, 1, "S002", "SCHEDULES", "structural", sheet_kind="schedule")]
    return sb.findings(rows, [Chunk("c", "p", "EMBED PLATE SCHEDULE", None)], lambda d, n: page)


@pytest.mark.parametrize("rotate", [0, 90])
def test_the_one_blank_cell_is_found(rotate):
    (f,), notes = _found({(4, 2): ""}, rotate=rotate)
    assert notes == [] and f.facts == {"mark": "EP4", "sheet": "S002", "columns": "LIVE LOAD"}
    b, spot = f.evidence[0]["bbox"], (300, TOP + ROW * 4.5)  # boxes are stored unrotated
    x, y = spot if not rotate else (spot[1], 700 - spot[0])
    assert b["x"] < x < b["x"] + b["width"] and b["y"] < y < b["y"] + b["height"]


def test_a_full_an_optional_and_a_merged_row_say_nothing():
    assert _found() == ([], [])
    assert _found({(4, 2): "", (5, 2): ""}) == ([], [])  # two blanks: the column is optional
    assert _found({(4, 3): ""}) == ([], [])              # remarks
    assert _found({(4, 2): "", (4, 3): ""}, merged=4) == ([], [])  # one wide cell, "SEE PLAN"
    assert _found({(0, 2): "STIRRUPS", (4, 2): ""}) == ([], [])    # reinforcing is out of scope


def test_an_embed_schedule_is_the_schedule_of_ep_marks():
    assert rfi_checks.title_names_family("EMBED SCHEDULE", "EP")
    assert not rfi_checks.title_names_family("DOOR SCHEDULE", "EP")
    f = rfi_checks.Finding(check_type="unscheduled_mark", fingerprint="x", confidence="high", subject="", question="",
                           evidence=[], facts={"mark": "EP12"})
    assert rfi_review.mark_is_element(f, {"name": "Embed plates & weld plates"})
    assert not rfi_review.mark_is_element(f, {"name": "Pile embedment & cutoff"})
