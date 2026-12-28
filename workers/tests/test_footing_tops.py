"""footing_tops: a footing top as high as the slab (Navy tower bidder Q23, S-120 against D3/S-320)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from footing_tops import footing_tops_at_slab  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

PLAN = ("N1\nSLAB-ON-GRADE. ELEVATION TOP OF SLAB = 100'-0\"\nN2\nELEVATION TOP OF SLAB = 98'-6\"\n"
        "TOF 98' - 8\"\nTOF 97'-4\"\nTOF 98'-8\"\n{}\nD3\nS-320\nSTEP\nFOOTING")
DETAIL = "D3\nSECTION\nTOF\n98' - 8\"\nTOF\n97' - 2\"\nTOC\n100'-0\""


def _run(plan, detail=DETAIL, ocr=False):
    pages = [Page("p0", "d", 1, 1, "S-120"), Page("p1", "d", 2, 2, "S-320")]
    return footing_tops_at_slab(pages, [Chunk("c0", "p0", plan, None, ocr=ocr), Chunk("c1", "p1", detail, None)])[0]


def test_a_footing_as_high_as_the_slab_is_raised_with_the_section_it_cuts():
    (f,) = _run(PLAN.format("TOF 100' - 0\""))
    assert f.subject == "Top of footing 100' - 0\" on S-120 is as high as the slab"
    assert [e["sheetNumber"] for e in f.evidence] == ["S-120", "S-120", "S-320"]
    assert "97' - 2\" and 98' - 8\"" in f.question


def test_what_says_nothing():
    # 98'-8" is above the recessed slab only, never the main one.
    assert _run(PLAN.format("")) == []
    # Another datum, OCR, no slab top printed, and a set whose TOF is the slab edge.
    assert _run(PLAN.format("TOF 114'-0\"")) == []
    assert _run(PLAN.format("TOF 100'-0\""), ocr=True) == []
    assert _run(PLAN.format("TOF 100'-0\"").replace("TOP OF SLAB", "SLAB")) == []
    assert _run(PLAN.format("TOF 100'-0\"\n" * 3)) == []
    # The section prints that top too: still raised, without calling the section different.
    (f,) = _run(PLAN.format("TOF 100'-0\""), DETAIL + "\nTOF 100'-0\"")
    assert "S-320" not in f.question
