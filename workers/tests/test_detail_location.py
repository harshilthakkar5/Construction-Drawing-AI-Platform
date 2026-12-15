"""A detail titled for a grid location the plan pointing at it does not have (detail_location.py)."""
import sys
from pathlib import Path
from types import SimpleNamespace as N

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import detail_location as dl  # noqa: E402
import grid  # noqa: E402
from pilaster_width import _display_lines  # noqa: E402

COLUMNS = {"6": 100.0, "7": 220.0, "8": 340.0}
ROWS = {"A": 100.0, "B": 220.0, "C": 340.0, "D": 460.0}


def _detail_sheet(doc, title="PILASTER AT 8/B.7"):
    page = doc.new_page(width=900, height=700)
    page.insert_text((100, 560), "10", fontsize=30)
    page.insert_text((160, 555), "3/4\" = 1'-0\"", fontsize=8)
    page.insert_text((240, 555), title, fontsize=12)
    page.insert_text((620, 560), "11", fontsize=30)
    page.insert_text((680, 555), "SECTION AT 3/S-201", fontsize=12)  # a sheet, never a grid
    return page


def _plan(doc):
    page = doc.new_page(width=900, height=700)
    page.insert_text((330, 335), "10", fontsize=8)  # the symbol, at grid 8/C
    page.insert_text((322, 345), "S-323", fontsize=8)
    return page


def _rows():
    return [N(document_id="d", page_number=1, combined_page_number=1, sheet_number="S-101B", sheet_kind="plan"),
            N(document_id="d", page_number=2, combined_page_number=2, sheet_number="S-323", sheet_kind="detail")]


def _run(monkeypatch, title="PILASTER AT 8/B.7", rows=ROWS):
    doc = fitz.open()
    _plan(doc)
    _detail_sheet(doc, title)
    monkeypatch.setattr(grid, "page_grid", lambda page: (COLUMNS, rows))
    pages = _rows()
    found, _ = dl.findings(pages[:1], [], lambda d, n: doc[n - 1], every=pages)
    return found


def test_a_title_row_naming_a_grid_pair_is_read_and_a_sheet_reference_is_not():
    doc = fitz.open()
    titles = dl.titles(_display_lines(_detail_sheet(doc)))
    assert titles == {"10": ("PILASTER AT 8/B.7", [("8", "B.7")])}


def test_a_name_is_absent_only_when_every_plan_grid_is_read_and_lacks_it():
    assert dl.absent([("8", "B.7")], [(COLUMNS, ROWS)]) == ["B.7"]
    assert dl.absent([("8", "C")], [(COLUMNS, ROWS)]) == []
    assert dl.absent([("8", "B.7")], [(COLUMNS, {"B.7": 1.0, **ROWS})]) == []
    assert dl.absent([("8", "B.7")], [(COLUMNS, {"A": 1.0, "B": 2.0})]) == []  # a grid read too thinly says nothing
    assert dl.absent([("8", "B.7")], []) == []


def test_a_detail_titled_at_a_grid_the_plan_lacks_is_raised_with_the_symbols_crossing(monkeypatch):
    found = _run(monkeypatch)
    assert len(found) == 1
    f = found[0]
    assert f.check_type == "detail_location"
    assert "8/C" in f.question and "B.7" in f.question and "10/S-323" in f.question
    assert f.facts["missing"] == ["B.7"]
    assert [e["role"] for e in f.evidence] == ["finding", "context"]


def test_a_detail_titled_at_a_grid_the_plan_has_is_quiet(monkeypatch):
    assert _run(monkeypatch, title="PILASTER AT 8/C") == []
    assert _run(monkeypatch, rows={"B.7": 280.0, **ROWS}) == []
