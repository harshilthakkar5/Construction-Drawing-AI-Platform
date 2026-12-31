"""mark_notes: a plan note at a mark against that mark's own schedule row (Grand Island S201 / S202, CF11-0C)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mark_notes import lengths, mark_note_conflicts  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

NOTE = ("W3\nAT 'CF11-0C' FOOTING:\n• \nPOUR FOOTING 3'-0\" \nTHICK TO BACK OF 'W3' \nWALL PER DETAIL 3/S402\n• \n"
        "EXTEND KEYWAY TO 7'-0\" \nBELOW TOP OF FTG.\n1\nT.O.F.: 87'-0\"")
ROWS = ("CF7-6C\n7'-6\"\nCONT.\n1'-8\"\nLONGITUDINAL: #5's AT 12\"o.c. TOP & BOTT.\nEXTEND KEYWAY 4'-0\" BELOW T.O. FOOTING\n"
        "CF11-0C\n11'-0\"\nCONT.\n1'-8\"\nTRANSVERSE: #8's AT 15\"o.c. BOTT. & TOP\n"
        "THICKEN FOOTING TO 3'-0\" THICK TO BACK OF\nRETAINING WALL PER DETAIL 3/S402;\n"
        "EXTEND KEYWAY 7'-6\" BELOW TOP OF FOOTING\nRF8x17G\n8'-0\"")


def _run(*notes, rows=ROWS, ocr=False, discipline="structural"):
    pages = [Page(f"p{i}", "d", i, i, f"S20{i + 1}", discipline=discipline) for i in range(len(notes) + 1)]
    chunks = [Chunk("rows", "p0", rows, None)] + [Chunk(f"n{i}", f"p{i}", n, None, ocr=ocr) for i, n in enumerate(notes)]
    return mark_note_conflicts(pages, chunks)[0]


def test_a_note_deeper_than_its_schedule_row_is_one_finding_over_every_sheet_it_is_on():
    (f,) = _run(NOTE, NOTE)
    assert f.subject == "CF11-0C footing: 7'-0\" in the plan note, 7'-6\" in its schedule entry"
    assert "footing CF11-0C on S201 and S202 says \"EXTEND KEYWAY TO 7'-0\" BELOW TOP\"" in f.question
    assert [e["sheetNumber"] for e in f.evidence] == ["S201", "S202", "S201"]


@pytest.mark.parametrize("note", [
    NOTE.replace("7'-0", "7'-6"),                                  # they agree
    NOTE.replace("CF11-0C", "CF12-0C"),                            # another footing
    NOTE.replace("EXTEND KEYWAY", "EXTEND DRAIN PIPE"),            # another subject
    NOTE.replace("BELOW TOP OF FTG", "ABOVE BOTTOM OF FTG"),       # another measurement
    NOTE.replace("7'-0\" ", "7'-0\" O.C. "),                       # a spacing
    NOTE + "\nAT 'CF11-0C' FOOTING:\nEXTEND KEYWAY TO 6'-0\"\nBELOW TOP OF FTG.",  # the notes differ by place
])
def test_what_says_nothing(note):
    assert _run(note) == []


def test_ocr_other_trades_and_two_entries_say_nothing():
    assert _run(NOTE, ocr=True) == []
    assert _run(NOTE, discipline="plumbing") == []
    assert _run(NOTE, rows=ROWS + "\nCF11-0C\nEXTEND KEYWAY 7'-0\" BELOW TOP OF FOOTING") == []


def test_a_mixed_fraction_is_read_whole_and_a_bar_size_never():
    assert [r[0] for r in lengths("LEDGE DEPTH 1'-4 1/2\" BELOW TOP; #5\" HOOK BELOW TOP")] == [16.5]
