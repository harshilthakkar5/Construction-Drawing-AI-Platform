"""A pilaster drawn on the plan a different width from its detail (pilaster_width.py)."""
import sys
from pathlib import Path
from types import SimpleNamespace as N

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pilaster_width as pw  # noqa: E402

PPF = 9.0  # 1/8" = 1'-0"


def _dashed(page, a, b, dash=4.5):
    """A straight dashed line the way S-101B draws a pilaster: separate short pieces."""
    (x0, y0), (x1, y1) = a, b
    length = max(abs(x1 - x0), abs(y1 - y0))
    t = 0.0
    while t < length:
        e = min(t + dash, length)
        f0, f1 = t / length, e / length
        page.draw_line((x0 + (x1 - x0) * f0, y0 + (y1 - y0) * f0), (x0 + (x1 - x0) * f1, y0 + (y1 - y0) * f1), width=0.84)
        t = e + dash


def _plan(page, left, width_ft, wall_y=400, wall_from=50, wall_to=750):
    """A wall along y = wall_y with a pilaster bracket `width_ft` wide standing on it."""
    page.draw_line((wall_from, wall_y), (wall_to, wall_y), width=1.68)
    page.draw_line((wall_from, wall_y + 6), (wall_to, wall_y + 6), width=1.68)
    right = left + width_ft * PPF
    _dashed(page, (left, wall_y - 9), (right, wall_y - 9))
    _dashed(page, (left, wall_y - 9), (left, wall_y + 6))
    _dashed(page, (right, wall_y - 9), (right, wall_y + 6))
    return fitz.Rect(left, wall_y - 9, right, wall_y + 6)


def _symbol(page, x, y, number="6", sheet="S-323"):
    page.insert_text((x, y), number, fontsize=8)
    page.insert_text((x - 8, y + 10), sheet, fontsize=8)


def _detail(page, chain=("1'-3\"", "1'-3\"")):
    """Detail 6: a TYPICAL PILASTER view (wall, width chain, title) beside a corner view."""
    page.draw_line((100, 200), (500, 200), width=1.4)  # the view's wall
    page.draw_line((100, 230), (500, 230), width=1.4)
    x = 230
    for text in chain:
        page.insert_text((x, 300), text, fontsize=8)
        x += 60
    page.insert_text((250, 360), "TYPICAL PILASTER", fontsize=8)
    page.insert_text((680, 300), "1'-0\"", fontsize=8)
    page.insert_text((730, 300), "SEE PLAN", fontsize=8)
    page.insert_text((660, 360), "TYPICAL CORNER PILASTER", fontsize=8)
    page.insert_text((100, 560), "6", fontsize=30)
    page.insert_text((140, 555), "3/4\" = 1'-0\"", fontsize=8)
    page.insert_text((220, 555), "GRADE BEAM PILASTERS", fontsize=12)
    page.insert_text((620, 560), "7", fontsize=30)  # the next detail on the row bounds this one


def test_a_dashed_outline_on_a_wall_is_found_and_a_corner_one_is_not_typical():
    doc = fitz.open()
    page = doc.new_page(width=800, height=600)
    box = _plan(page, 300, 3.0)
    segs = pw._segments(page)
    found = [b for b in pw.outlines(segs, PPF) if abs(b.x0 - box.x0) < 1]
    assert len(found) == 1 and round(found[0].width / PPF, 2) == 3.0
    assert pw.along_wall(found[0], segs, PPF) == "h"

    corner = doc.new_page(width=800, height=600)
    box = _plan(corner, 300, 3.0, wall_from=50, wall_to=320)  # the wall stops inside the outline
    segs = pw._segments(corner)
    found = [b for b in pw.outlines(segs, PPF) if abs(b.x0 - box.x0) < 1]
    assert found and pw.along_wall(found[0], segs, PPF) is None


def test_the_marked_outline_is_the_nearest_and_clearly_so():
    a, b = fitz.Rect(100, 100, 127, 115), fitz.Rect(300, 100, 327, 115)
    assert pw.marked((90, 90), [a, b], PPF) == a
    assert pw.marked((213, 90), [a, b], PPF) is None  # too far from both
    c = fitz.Rect(70, 100, 97, 115)
    assert pw.marked((98, 90), [a, c], PPF) is None  # two equally near: no telling which it marks


def test_the_detail_width_is_the_typical_views_chain():
    doc = fitz.open()
    page = doc.new_page(width=800, height=600)
    _detail(page)
    width, title, texts = pw.detail_width(page, "6")
    assert (width, title, texts) == (30, "TYPICAL PILASTER", ["1'-3\"", "1'-3\""])
    assert pw.detail_width(page, "4") is None  # no such detail

    plain = doc.new_page(width=800, height=600)
    _detail(plain, chain=("SEE PLAN",))  # the typical view gives no length
    assert pw.detail_width(plain, "6") is None


def _set(width_ft):
    doc = fitz.open()
    plan = doc.new_page(width=800, height=600)
    plan.insert_text((600, 560), "1/8\" = 1'-0\"", fontsize=8)
    _plan(plan, 300, width_ft)
    _symbol(plan, 280, 360)
    _detail(doc.new_page(width=800, height=600))
    rows = [N(document_id="d", page_number=1, combined_page_number=1, sheet_number="S-101B", sheet_kind="plan", region_text=None),
            N(document_id="d", page_number=2, combined_page_number=2, sheet_number="S-323", sheet_kind="detail", region_text=None)]
    return doc, rows


def test_a_plan_pilaster_wider_than_its_detail_is_raised_once():
    doc, rows = _set(3.0)
    found, notes = pw.findings(rows, [], lambda d, n: doc[n - 1], every=rows)
    assert len(found) == 1 and not notes
    f = found[0]
    assert f.check_type == "pilaster_width"
    assert "drawn 3'-0\" wide" in f.question and "1'-3\" + 1'-3\" = 2'-6\"" in f.question
    assert f.evidence[0]["sheetNumber"] == "S-101B"


def test_a_plan_pilaster_drawn_at_the_detail_width_is_quiet():
    doc, rows = _set(2.5)
    assert pw.findings(rows, [], lambda d, n: doc[n - 1], every=rows)[0] == []
