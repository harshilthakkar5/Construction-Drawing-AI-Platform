"""Where a plan calls out a detail, and which details defer a value to the
plan — read off the words, no model. Synthetic pages."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import fitz  # noqa: E402
import pytest  # noqa: E402

import callouts  # noqa: E402
import review_aids  # noqa: E402


def _w(x0, y0, x1, y1, text):
    return (x0, y0, x1, y1, text, (x0, y0, x1, y1))


def test_an_inline_callout_is_read_like_a_stacked_one_leland_rfi_009():
    # S2.31-A: "10/" then "S4.10" on one line beside the section triangle.
    words = [_w(1297, 535, 1310, 545, "10/"), _w(1314, 535, 1337, 545, "S4.10"),
             _w(1411, 415, 1417, 425, "13"), _w(1405, 429, 1428, 439, "S4.10"),
             _w(1500, 535, 1510, 545, "7/"), _w(1600, 535, 1623, 545, "S4.10")]  # "7/" too far from its sheet
    got = sorted((c["detail"], c["form"]) for c in callouts.section_callouts(words, "S4.10"))
    assert got == [("10", "inline"), ("13", "stacked")]
    assert [c["detail"] for c in callouts.section_callouts([_w(0, 0, 40, 10, "10/S4.10")], "S4.10")] == ["10"]
    assert callouts.section_callouts(words, "S4.01") == []


def test_any_callouts_finds_every_sheet_a_page_points_at():
    words = [_w(10, 0, 16, 10, "9"), _w(2, 14, 25, 24, "S4.00"),
             _w(100, 14, 113, 24, "6/"), _w(116, 14, 139, 24, "S4.03"),
             _w(200, 14, 240, 24, "NOTES")]
    assert sorted((c["detail"], c["sheet"]) for c in callouts.any_callouts(words)) == [("6", "S4.03"), ("9", "S4.00")]


def test_a_number_beside_the_sheet_wins_over_a_room_number_above_it():
    # Denver A-410: room tag "153" sits above an elevation tag reading "7 A-410".
    words = [_w(1950, 1255, 1966, 1265, "153"), _w(1948, 1270, 1954, 1280, "7"), _w(1957, 1270, 1980, 1280, "A-410")]
    assert [(c["detail"], c["form"]) for c in callouts.section_callouts(words, "A-410")] == [("7", "inline")]


def _detail_sheet():
    doc = fitz.open()
    page = doc.new_page(width=1200, height=800)
    # Detail 10, titled only by its own reference, deferring T.O.C. to the plan.
    page.insert_text((300, 100), "T.O.C.", fontsize=8)
    page.insert_text((300, 110), "SEE PLAN", fontsize=8)
    page.insert_text((60, 300), "10", fontsize=14)
    page.insert_text((90, 296), "10/S4.10", fontsize=10)
    page.insert_text((90, 308), "SCALE: 1/4\" = 1'-0\"", fontsize=7)
    # Detail 11, beside it, deferring nothing.
    page.insert_text((800, 100), "T.O.C. = -4'-0\"", fontsize=8)
    page.insert_text((660, 300), "11", fontsize=14)
    page.insert_text((690, 296), "BASEMENT WALL DETAIL", fontsize=10)
    page.insert_text((690, 308), "SCALE: 1/4\" = 1'-0\"", fontsize=7)
    return doc, page


def test_a_match_line_note_written_upwards_takes_no_grid_bubble_above_it():
    """8238 A-101: "SEE 2 / A-101" runs up the match line under grid bubble 23."""
    words = [(1146, 1457, 1156, 1467, "23", None), (1145, 1496, 1155, 1522, "A-101", None),
             (1145, 1524, 1155, 1527, "/", None), (1145, 1529, 1155, 1535, "2", None)]
    words = [(*w[:5], w[:4]) for w in words]
    assert callouts.any_callouts(words) == []
    # An elevation marker with its sheet written upwards has no slash: 8981's "7" over "I-403".
    assert [c["detail"] for c in callouts.any_callouts([w for w in words if w[4] != "/"])] == ["23"]


def test_a_reference_only_title_is_a_detail_title_and_its_deferral_is_found():
    doc, page = _detail_sheet()
    titles = {n: t for n, t, _ in review_aids.detail_titles(review_aids._display_lines(page))}
    assert titles == {"10": "10/S4.10", "11": "BASEMENT WALL DETAIL"}
    assert review_aids.deferred_details(page, None) == {"10"}
    # Only inside the cited box.
    assert review_aids.deferred_details(page, {"x": 250, "y": 80, "width": 200, "height": 50}) == {"10"}
    assert review_aids.deferred_details(page, {"x": 700, "y": 80, "width": 200, "height": 50}) == set()


def test_a_room_area_over_an_elevation_marker_is_not_a_detail_number():
    # VA San Diego AE102C: "107 SF" sits over the marker "16 / AE705", whose number is outside the circle.
    words = [_w(2050, 600, 2062, 608, "107"), _w(2065, 600, 2073, 608, "SF"), _w(2046, 612, 2070, 620, "AE705")]
    assert callouts.section_callouts(words, "AE705") == []
    assert [c["detail"] for c in callouts.section_callouts(words[:1] + words[2:], "AE705")] == ["107"]


def test_a_drawing_lists_part_number_is_not_a_detail_number():
    # Sioux Falls GI102: "10 MECHANICAL" heads the rows MH000, MH101 of the drawing list.
    head = [_w(400, 600, 410, 610, "10"), _w(413, 600, 470, 610, "MECHANICAL")]
    assert callouts.any_callouts(head + [_w(400, 622, 430, 632, "MH101")]) == []
    assert callouts.any_callouts([head[0], _w(413, 600, 416, 610, "-"), _w(419, 600, 450, 610, "MECH"),
                                  _w(400, 622, 430, 632, "MH101")]) == []
    # A label beside the bubble stands off its ring.
    label = [_w(400, 600, 410, 610, "1"), _w(430, 600, 470, 610, "ALONG")]
    assert [c["detail"] for c in callouts.any_callouts(label + [_w(392, 614, 420, 624, "SF502")])] == ["1"]
