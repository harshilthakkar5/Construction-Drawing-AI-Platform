"""A detail view drawn for grid locations that sizes nothing, where the plan prints no length there (deferred_at_grid.py)."""
import sys
from pathlib import Path
from types import SimpleNamespace as N

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import deferred_at_grid as dg  # noqa: E402
import grid  # noqa: E402
import plan_match  # noqa: E402

COLUMNS = {"1": 600.0, "7": 150.0}
ROWS = {"A": 100.0, "B": 400.0}
PPF = 9.0


def _detail_sheet(doc, title="CORNER PILASTER AT 1/A & 7/A", bold=True, size="SEE PLAN"):
    page = doc.new_page(width=900, height=700)
    page.insert_text((100, 560), "6", fontsize=30)
    page.insert_text((140, 555), "GRADE BEAM PILASTERS", fontsize=14, fontname="hebo")
    page.insert_text((300, 400), title, fontsize=12, fontname="hebo" if bold else "helv")
    page.insert_text((320, 300), size, fontsize=12)       # a dimension's text, over the view
    page.insert_text((400, 330), "3\"", fontsize=12)      # cover, not a size
    page.insert_text((300, 320), "TIES @ 12\" OC", fontsize=12)
    return page


def _plan(doc, near=()):
    page = doc.new_page(width=900, height=700)
    page.insert_text((300, 600), "6", fontsize=8)  # the symbol
    page.insert_text((292, 610), "S-323", fontsize=8)
    page.insert_text((590, 140), "1'-0\"", fontsize=8)  # a wall thickness, 4.5 ft from 1/A
    for x, y in near:
        page.insert_text((x, y), "2'-6\"", fontsize=8)
    return page


def _run(monkeypatch, rows=ROWS, near=(), **detail):
    doc = fitz.open()
    _plan(doc, near)
    _detail_sheet(doc, **detail)
    monkeypatch.setattr(grid, "page_grid", lambda page: (COLUMNS, rows))
    monkeypatch.setattr(plan_match, "page_scales", lambda page: [PPF])
    pages = [N(document_id="d", page_number=1, combined_page_number=1, sheet_number="S-101A", sheet_kind="plan"),
             N(document_id="d", page_number=2, combined_page_number=2, sheet_number="S-323", sheet_kind="detail")]
    found, _ = dg.findings(pages[:1], [], lambda d, n: doc[n - 1], every=pages)
    return found


def test_a_view_at_grid_crossings_that_defers_its_size_is_raised_when_the_plan_prints_none(monkeypatch):
    found = _run(monkeypatch)
    assert len(found) == 1
    f = found[0]
    assert f.check_type == "deferred_at_grid"
    assert f.facts["at"] == ["1/A", "7/A"] and f.facts["detail"] == "6/S-323"
    assert "1/A and 7/A" in f.question and "corner pilaster" in f.question and "S-101A" in f.question
    assert [e["sheetNumber"] for e in f.evidence] == ["S-323", "S-101A", "S-101A"]


def test_only_the_crossings_the_plan_leaves_undimensioned_are_named(monkeypatch):
    found = _run(monkeypatch, near=[(150, 120)])  # a length printed at 7/A
    assert found[0].facts["at"] == ["1/A"]


def test_quiet_when_the_plan_dimensions_every_crossing(monkeypatch):
    assert _run(monkeypatch, near=[(150, 120), (605, 95)]) == []


def test_quiet_when_the_view_sizes_the_element_itself(monkeypatch):
    assert _run(monkeypatch, size="2'-6\"") == []


def test_quiet_when_the_title_is_a_note_not_a_bold_view_title(monkeypatch):
    assert _run(monkeypatch, bold=False) == []


def test_quiet_when_the_plan_has_no_such_grid_line(monkeypatch):
    assert _run(monkeypatch, rows={"B": 400.0, "C": 500.0, "D": 600.0}) == []


def test_a_pair_is_found_either_way_round():
    assert dg.crossing(("A", "1"), COLUMNS, ROWS) == ("1/A", (600.0, 100.0))
    assert dg.crossing(("1", "Z"), COLUMNS, ROWS) is None
