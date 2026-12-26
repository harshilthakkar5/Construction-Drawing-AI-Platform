"""deferral_loops: two disciplines' notes each sending the reader to the other for
one value (Warner Park 9502: S200 ledge elevations vs A400)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rfi_checks import Chunk, Page  # noqa: E402
from deferral_loops import deferral_loops  # noqa: E402

S200 = Page("p1", "d1", 1, 1, "S200", discipline="structural")
A400 = Page("p2", "d1", 2, 2, "A400", discipline="architectural")
A401 = Page("p3", "d1", 3, 3, "A401", discipline="architectural")
STRUCT = "TL = 108' - 8\"\nSEE ARCH FOR\nLEDGE\nELEVATIONS,\nTYP\n116'-2 3/8\""
ARCH = "MSN-2\nCONCRETE LEDGE - SEE\nSTRUCTURAL FOR ELEVATIONS\nGRADE - SEE CIVIL"


def run(*texts):
    pages = {p.sheet_number: p for p in (S200, A400, A401)}
    chunks = [Chunk(f"c{i}", pages[s].id, t, None) for i, (s, t) in enumerate(texts)]
    return deferral_loops(list(pages.values()), chunks)[0]


def test_two_notes_pointing_at_each_other_for_one_value_are_one_finding():
    found = run(("S200", STRUCT), ("A400", ARCH), ("A401", ARCH))
    assert len(found) == 1
    f = found[0]
    assert f.check_type == "deferral_loop" and f.facts["topic"] == "ledge elevation"
    assert [e["sheetNumber"] for e in f.evidence] == ["A400", "S200", "A401"]
    assert "SEE ARCH FOR LEDGE ELEVATIONS" in f.question and "SEE STRUCTURAL FOR ELEVATIONS" in f.question


def test_one_way_pointers_or_no_shared_value_are_not_a_loop():
    assert run(("A400", ARCH)) == []  # nothing points back
    assert run(("S200", STRUCT), ("A400", ARCH.replace("LEDGE", "PIER"))) == []  # another element
    # Same element, no value named on one side (Ops: "SUPPORT FRAME; SEE STRUCTURAL").
    assert run(("S200", "HOSE REEL SUPPORT, SEE ARCH FOR LOCATION"), ("A400", "EQUIPMENT SUPPORT FRAME; SEE STRUCTURAL")) == []
    # A pointer to the sheet's own discipline is not one drawing deferring to another.
    assert run(("S200", "SEE STRUCTURAL FOR LEDGE ELEVATIONS"), ("A400", ARCH)) == []


def test_a_new_thought_after_a_dash_is_not_the_value_asked_for():
    # 7952 A-403: the slab slopes per structure; keeping its elevation is the note's own instruction.
    arch = "SLAB SLOPE, SEE STRUCTURAL FOR SLAB - KEEP CONSISTENT ELEVATION"
    assert run(("S200", "SEE ARCH FOR SLAB ELEVATIONS"), ("A400", arch)) == []
