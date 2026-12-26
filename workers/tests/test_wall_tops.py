"""wall_tops: site walls whose tops the grading plan leaves out (Madison 8595 Addendum 4, L200)."""

import sys
from pathlib import Path

import fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import wall_tops  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

DETAIL = "NOM. HEIGHT 18\"\nSEE GRADING PLAN\nFOR TOP OF WALL"
LABEL = "SINGLE FACE RETAINING WALL,\nOR APPROVED EQUAL"


def run(tops, labels=(LABEL,) * 3, detail=DETAIL, rotate=0, title="GRADING PLAN", twice=False, reviewed=None, ocr=False):
    """A layout plan with one symbol per label, the grading plan with `tops`, and the detail sheet."""
    doc = fitz.open()

    def sheet():
        w, h = (1000, 800) if rotate in (0, 180) else (800, 1000)
        page = doc.new_page(width=w, height=h)
        page.set_rotation(rotate)
        # Upright as a person reads the sheet, whatever its /Rotate.
        return lambda x, y, text, size=8: page.insert_text(
            fitz.Point(x, y) * page.derotation_matrix, text, fontsize=size, rotate=rotate)

    put = sheet()
    for i, label in enumerate(labels):
        put(100, 100 + 120 * i, label)
        put(80, 96 + 120 * i, "9")
        put(70, 107 + 120 * i, "L500")
    for _ in range(1 + twice):
        put = sheet()
        put(700, 750, title, 14)
        for i, t in enumerate(tops):
            put(150, 100 + 60 * i, t)
    sheet()(300, 300, detail)
    names = ["L100", "L200"] + ["L200"] * twice + ["L500"]
    rows, chunks = [], []
    for i, name in enumerate(names):
        kind = "detail" if name == "L500" else "plan"
        rows.append(Page(f"p{i}", "d", i + 1, i + 1, name, discipline="landscape", sheet_kind=kind))
        chunks.append(Chunk(f"c{i}", f"p{i}", doc[i].get_text(), None, ocr=ocr and name == "L200"))
    pages = rows if reviewed is None else [r for r in rows if r.sheet_number in reviewed]
    return wall_tops.findings(pages, chunks, lambda d, n: doc[n - 1], every=rows)[0], doc


@pytest.mark.parametrize("rotate", [0, 90, 270])
def test_fewer_tops_than_walls_is_found(rotate):
    found, doc = run(["TW853.20+", "TW 851.60+", "851.40"], rotate=rotate)
    f, = found
    assert f.check_type == "wall_top_missing" and f.confidence == "medium"
    assert f.facts == {"detail": "L500", "plan": "L100", "gradingPlan": "L200", "walls": 3, "tops": 2}
    assert "L100 calls out 3 such walls" in f.question and "prints only 2 (TW853.20, TW 851.60)" in f.question
    # The boxes are in the page's own space: the words come back out of them.
    for e in f.evidence:
        b, page = e["bbox"], doc[e["pageNumber"] - 1]
        words = page.get_text(clip=fitz.Rect(b["x"], b["y"], b["x"] + b["width"], b["y"] + b["height"]) + (-1, -1, 1, 1))
        assert {"L100": "RETAINING WALL", "L500": "GRADING PLAN", "L200": "TW"}[e["sheetNumber"]] in words


def test_a_plan_with_no_tops_at_all_is_found_and_a_sheet_in_the_set_twice_counts_once():
    assert run([], labels=(LABEL,))[0][0].facts["tops"] == 0
    assert run(["TW 851.60"] * 2, twice=True)[0][0].facts["tops"] == 2


def test_enough_tops_say_nothing():
    for tops in (["TW 851.60"] * 3, ["T/W = 851.60"] * 3, ["T.O. WALL EL. 851.60"] * 3, ["TOW: 104'-0\""] * 3, ["851.60 TW"] * 3):
        assert run(tops)[0] == [], tops


def test_only_new_walls_with_that_detail_count():
    assert run([], labels=("EXISTING RETAINING WALL", "REMOVE RETAINING WALL", "5\" CONCRETE WALK"))[0] == []


def test_silent_without_the_pointer_or_a_readable_grading_plan():
    assert run([], detail="NOM. HEIGHT 18\"\nTOP OF WALL")[0] == []
    assert run([], detail="SEE GRADING PLAN\nFOR SPOT ELEVATIONS")[0] == []
    assert run([], title="PLANTING PLAN")[0] == []
    assert run([], title="SEE GRADING PLAN")[0] == []
    assert run([], ocr=True)[0] == []


def test_a_review_needs_one_of_the_sheets():
    assert run([], reviewed=("L200",))[0]
    assert run([], reviewed=())[0] == []
