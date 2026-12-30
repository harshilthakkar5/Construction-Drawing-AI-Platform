"""section_thickness: a wall drawn one thickness on the plan and dimensioned
another in its section (Madison 9502, 2/S800 cut through S200's stoop walls)."""

import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import section_thickness as st  # noqa: E402
from rfi_checks import Page  # noqa: E402

PLAN, DETAIL = 9.0, 54.0  # 1/8" and 3/4" to the foot


def _plan(inches, mark="", footing=True):
    doc = fitz.open()
    page = doc.new_page(width=900, height=700)
    page.insert_text((400, 680), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    page.draw_circle((200, 300), 15)
    page.insert_text((197, 296), "2", fontsize=9)
    page.insert_text((186, 310), "S800", fontsize=9)
    if mark:
        page.insert_text((190, 330), mark, fontsize=8)
    page.draw_line((215, 300), (330, 300), width=0.5)
    right = 260 + inches / 12 * PLAN
    for x in (260, right):
        page.draw_line((x, 260), (x, 340), width=1.3)
    if footing:  # dashed
        for x in (253, right + 7):
            page.draw_line((x, 260), (x, 340), width=1, dashes="[8 5] 0")
    return doc


def _section(printed='8"', inches=8.0):
    doc = fitz.open()
    page = doc.new_page(width=900, height=700)
    a, b = 300, 300 + inches / 12 * DETAIL
    for x in (a, b):
        page.draw_line((x, 150), (x, 420), width=1.3)
        page.draw_line((x - 4, 254), (x + 4, 246), width=0.8)
    page.draw_line((a, 250), (b, 250), width=0.4)
    page.insert_text(((a + b) / 2 - 4, 246), printed, fontsize=9)
    page.insert_text((262, 520), "2", fontsize=20)
    page.insert_text((300, 515), "TYPICAL STOOP", fontsize=16)
    page.insert_text((300, 530), "SCALE: 3/4\" = 1'-0\"", fontsize=8)
    return doc


def _found(plan, section):
    docs = [plan, section]
    rows = [Page("p", "d0", 1, 1, "S200", "FOUNDATION PLAN", "structural", sheet_kind="plan"),
            Page("s", "d1", 1, 2, "S800", "DETAILS", "structural", sheet_kind="detail")]
    out, notes = st.findings(rows[:1], [], lambda d, n: docs[int(d[1:])][0], every=rows)
    assert notes == []
    return out


def test_a_wall_drawn_thicker_than_its_section_says_is_found():
    f, = _found(_plan(12), _section())
    assert f.facts["planInches"] == 12 and f.facts["sectionInches"] == [8]
    assert "S200 draws the wall cut by section 2/S800 about 12\" thick" in f.question and "dimensions the wall 8\"" in f.question
    assert [e["sheetNumber"] for e in f.evidence] == ["S200", "S800"]


def test_nothing_is_said_when_they_agree_or_it_cannot_be_known():
    assert _found(_plan(8), _section()) == []
    assert _found(_plan(12, mark="SIM"), _section()) == []
    assert _found(_plan(12), _section(inches=14.0)) == []        # the section itself is not drawn to scale
    assert _found(_plan(12), _section(printed="EMBED 8\"")) == []  # no wall thickness printed


def test_a_ledge_line_in_the_wall_is_part_of_it():
    assert st.walls([0, 4.5, 15], 9.0)[0][0] == 20 and st.walls([0, 9, 60, 69], 9.0) == [[12.0], [12.0]]


def test_a_section_broken_along_its_length_dimensions_no_wall():
    # 7528 8/S-503: "20'-6\" NTS", 1'-0", "23'-2\" NTS" along a lift pit; 1'-0" is the drain in its floor.
    segs = [(100, 50, 118, 50), (98, 52, 102, 48), (116, 52, 120, 48)]
    length = ("1'-0\"", (103, 40, 115, 47), "h")
    assert [d[0] for d in st.dimensioned([length], segs, 18.0)] == [12]
    assert st.dimensioned([length, ("20'-6\" NTS", (40, 40, 80, 47), "h")], segs, 18.0) == []


def test_a_dimension_nearer_another_title_sideways_is_nobodys():
    """Building 615 S-304: 4" of the portico stairs (titled at x 1512, drawn from x 1121) read as the awning's (x 504)."""
    titles = [("3", "AWNING", fitz.Rect(504, 1153, 733, 1187)), ("1", "STAIR LANDING", fitz.Rect(1512, 1353, 1752, 1388))]
    assert st.owner(560, 1000, titles)[0] == "3"
    assert st.owner(1133, 1100, titles) is None and st.owner(1600, 1000, titles) is None
