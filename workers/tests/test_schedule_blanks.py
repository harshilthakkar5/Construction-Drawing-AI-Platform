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
    own = {(i, 3): "" for i in range(1, 7)}
    assert _found({**own, (4, 2): "", (4, 3): "SEE 3/S5"}) == ([], [])  # its own remark says it (VA Gainesville PC-3)
    assert len(_found({**own, (4, 2): "", (5, 3): "SEE 3/S5"})[0]) == 1
    assert _found({(4, 2): "", (4, 3): ""}, merged=4) == ([], [])  # one wide cell, "SEE PLAN"
    assert _found({(0, 2): "STIRRUPS", (4, 2): ""}) == ([], [])    # reinforcing is out of scope


def test_a_mark_missing_from_a_panel_schedule_is_a_panels_not_a_piles():
    # No test set has tilt-up panels, so this drawing stands in: P-4 on the panel plan, P-1..P-3 scheduled.
    from dataclasses import replace
    from test_rfi_checks import chunk, page

    pages = [replace(page("p1", "S4.1"), discipline="structural"), replace(page("p2", "S1.1"), discipline="structural")]
    chunks = [chunk("t", "p1", "TILT-UP PANEL SCHEDULE\nMARK\nTHICKNESS\nP-1 7 1/4\"\nP-2 7 1/4\"\nP-3 9 1/4\"", ["P1", "P2", "P3"]),
              chunk("a", "p2", "P-1 P-2 P-3", ["P1", "P2", "P3"]), chunk("b", "p2", "P-4", ["P4"])]
    [f] = rfi_checks.unscheduled_marks(pages, chunks)[0]
    assert f.facts["mark"] == "P-4"
    assert rfi_review.mark_is_element(f, {"name": "Tilt-up panels"})
    assert not rfi_review.mark_is_element(f, {"name": "Drilled piers"})


def test_an_embed_schedule_is_the_schedule_of_ep_marks():
    assert rfi_checks.title_names_family("EMBED SCHEDULE", "EP")
    assert not rfi_checks.title_names_family("DOOR SCHEDULE", "EP")
    f = rfi_checks.Finding(check_type="unscheduled_mark", fingerprint="x", confidence="high", subject="", question="",
                           evidence=[], facts={"mark": "EP12"})
    assert rfi_review.mark_is_element(f, {"name": "Embed plates & weld plates"})
    assert not rfi_review.mark_is_element(f, {"name": "Pile embedment & cutoff"})


def test_a_w_mark_on_a_masonry_schedule_belongs_to_the_block_wall_review_too():
    f = rfi_checks.Finding(check_type="unscheduled_mark", fingerprint="x", confidence="high", subject="", question="",
                           evidence=[], facts={"mark": "W3", "schedule": "MASONRY WALL SCHEDULE"})
    assert rfi_review.mark_is_element(f, {"name": "Grouted CMU cells / bond beams (if in scope)"})
    assert rfi_review.mark_is_element(f, {"name": "Bearing / interior concrete walls"})  # as before
    f.facts["schedule"] = "WALL SCHEDULE"
    assert not rfi_review.mark_is_element(f, {"name": "Grouted CMU cells / bond beams (if in scope)"})


FIELDS = ["RETAINING WALL MARK", "MAX RETAINED HEIGHT", "FOOTING THICKNESS", "HEEL WIDTH", "TOE WIDTH", "STEM THICKNESS",
          "STEM REINFORCING"]


def _on_its_side(*marks, label=FIELDS[0], blank=()):
    """9361 S3002-1's retaining wall schedule: a field a line, a mark a column,
    and one spare column. blank: {(field, mark)}."""
    page = fitz.open().new_page(width=700, height=500)
    page.insert_text((200, 85), "RETAINING WALL SCHEDULE", fontsize=10)
    xs = [100, 240] + [240 + 60 * (i + 1) for i in range(len(marks) + 1)]
    for i, field in enumerate([label, *FIELDS[1:]]):
        y = TOP + ROW * i
        page.insert_text((108, y + 16), field, fontsize=7)
        for k, mark in enumerate(marks):
            if (field, mark) not in blank:
                page.insert_text((xs[k + 1] + 8, y + 16), mark if i == 0 else "18\"", fontsize=7)
    for i in range(len(FIELDS) + 1):
        page.draw_line((xs[0], TOP + ROW * i), (xs[-1], TOP + ROW * i), width=0.5)
    for x in xs:
        page.draw_line((x, TOP), (x, TOP + ROW * len(FIELDS)), width=0.5)
    rows = [Page("p", "d", 1, 1, "S302", "", "structural", sheet_kind="section")]
    return sb.findings(rows, [Chunk("c", "p", "RETAINING WALL SCHEDULE", None)], lambda d, n: page)[0]


def test_a_retaining_wall_schedule_is_read_with_its_marks_along_the_top():
    (f,) = _on_its_side("RW-1", blank={("HEEL WIDTH", "RW-1")})
    assert f.facts == {"mark": "RW-1", "sheet": "S302", "columns": "HEEL WIDTH"}
    box = f.evidence[0]["bbox"]
    assert box["x"] < 270 < box["x"] + box["width"] and box["y"] < TOP + ROW * 3.5 < box["y"] + box["height"]
    (f,) = _on_its_side("RW-1", "RW-2", blank={("TOE WIDTH", "RW-2")})
    assert f.facts["mark"] == "RW-2"


def test_a_full_an_unused_and_an_ordinary_table_on_its_side_say_nothing():
    assert _on_its_side("RW-1") == []  # its spare column is not a mark
    assert _on_its_side("RW-1", blank={("STEM REINFORCING", "RW-1")}) == []
    both = {("HEEL WIDTH", "RW-1"), ("HEEL WIDTH", "RW-2")}
    assert _on_its_side("RW-1", "RW-2", blank=both) == []  # a field neither wall needs
    assert _on_its_side("RW-1", label="WALL", blank={("HEEL WIDTH", "RW-1")}) == []


def test_a_retaining_wall_mark_belongs_to_the_retaining_walls():
    f = rfi_checks.Finding(check_type="unscheduled_mark", fingerprint="x", confidence="high", subject="", question="",
                           evidence=[], facts={"mark": "RW-2"})
    assert rfi_review.mark_is_element(f, {"name": "Retaining walls (building)"})
    assert not rfi_review.mark_is_element(f, {"name": "Water-retaining structures / tanks"})
    pages = [Page(i, "d", n, n, s, "", "structural") for n, (i, s) in enumerate([("a", "S302"), ("b", "S100")], 1)]
    chunks = [Chunk("1", "a", "RETAINING WALL SCHEDULE\nRETAINING WALL MARK\nRW-1\nHEEL WIDTH\n3'-6\"", None, ["RW1"]),
              Chunk("2", "b", "RW-1 [83'-0\"]\nRW-2 [84'-0\"]", None, ["RW1", "RW2"])]
    assert [f.facts["mark"] for f in rfi_checks.unscheduled_marks(pages, chunks)[0]] == ["RW-2"]
