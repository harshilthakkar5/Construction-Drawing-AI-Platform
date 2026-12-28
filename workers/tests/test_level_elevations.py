"""level_elevations: one named level marked at two heights. The negatives are the five
local bid sets' level heads (all agree); the positive case is made here."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from level_elevations import level_elevation_conflicts, readings  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402


def _run(*sheets):
    pages, chunks = [], []
    for i, (sheet, text) in enumerate(sheets):
        pages.append(Page(f"p{i}", "d", 1, 1, sheet, discipline="architectural"))
        chunks.append(Chunk(f"c{i}", f"p{i}", text, None))
    return level_elevation_conflicts(pages, chunks)[0]


def test_reads_level_heads_and_nothing_else():
    got = {(n, v, p) for n, v, p, *_ in readings(
        "SECOND FLOOR\n114' - 0\"\nFIRST FLOOR\nEL. 100'-0\"\nMEZZ. = 112'-6 1/2\"\n2nd Floor\n114'-8\"\n"
        "SECOND FLOOR PLAN\n12'-0\"\nLEVEL 1\n24' - 7 3/4\" R.O.\nROOF\n140'-0\"\nT.O. SECOND FLOOR SLAB\n113'-8\"")}
    assert got == {
        ("SECOND FLOOR", 1368, "114' - 0\""), ("FIRST FLOOR", 1200, "100'-0\""),
        ("MEZZANINE", 1350.5, "112'-6 1/2\""), ("SECOND FLOOR", 1376, "114'-8\""),
    }


def test_a_height_printed_above_its_level_is_not_read_from_the_line_below():
    """Madison 7662: the height comes first, so the next line is a ceiling height or a dimension."""
    assert readings("WD-1\n16' - 0\"\nLEVEL 2\n14' - 8 1/4\"") == []
    assert readings("0\"\nLEVEL 1\n12' - 0\"") == []
    assert readings("0\"\n-1' - 6\"\nLEVEL 1\n12' - 0\"") == []
    # A height above that belongs to the level over it changes nothing.
    assert [r[0] for r in readings("LEVEL 3\n26' - 7\"\nLEVEL 2\n16' - 0\"")] == ["LEVEL 3", "LEVEL 2"]


def test_a_level_marked_at_two_heights_is_raised_naming_the_odd_sheet_second():
    found = _run(
        ("A3.0", "FIRST FLOOR\n100' - 0\"\nSECOND FLOOR\n114' - 0\""),
        ("A3.1", "SECOND FLOOR\n114' - 0\""),
        ("S8.10", "SECOND FLOOR\n114' - 8\""),
    )
    assert len(found) == 1
    f = found[0]
    assert f.subject == "Second Floor elevation: 114' - 0\" on A3.0, 114' - 8\" on S8.10"
    assert f.facts["sheetsPerValue"] == [2, 1]


def test_agreement_split_levels_datums_and_three_heights_say_nothing():
    assert _run(("A1", "SECOND FLOOR\n114'-0\""), ("A2", "SECOND FLOOR\n114' - 0\"")) == []
    # One sheet giving two heights: a split level.
    assert _run(("A1", "SECOND FLOOR\n114'-0\"\nSECOND FLOOR\n116'-0\""), ("A2", "SECOND FLOOR\n114'-0\"")) == []
    # 14'-0" against 114'-0": another datum, not a conflict.
    assert _run(("A1", "SECOND FLOOR\n114'-0\""), ("S1", "SECOND FLOOR\n14'-0\"")) == []
    assert _run(("A1", "MEZZANINE\n112'-0\""), ("A2", "MEZZANINE\n112'-4\""), ("A3", "MEZZANINE\n113'-0\"")) == []
    # Under an inch apart is one height rounded two ways; OCR never counts.
    assert _run(("A1", "MEZZANINE\n112'-0\""), ("A2", "MEZZANINE\n112'-0 1/2\"")) == []
    pages = [Page("p0", "d", 1, 1, "A1"), Page("p1", "d", 1, 1, "A2")]
    chunks = [Chunk("c0", "p0", "MEZZANINE\n112'-0\"", None), Chunk("c1", "p1", "MEZZANINE\n113'-0\"", None, ocr=True)]
    assert level_elevation_conflicts(pages, chunks)[0] == []
