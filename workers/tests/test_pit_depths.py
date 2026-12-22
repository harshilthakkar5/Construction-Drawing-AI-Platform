"""pit_depths: one pit given two different depths by two disciplines. The real
texts are 9358's (P600 plumbing schedule, S8.00 sump pit detail), which agree."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rfi_checks import Chunk, Page  # noqa: E402
from pit_depths import depth_readings, inches, pit_depth_conflicts  # noqa: E402

S800 = Page("p1", "d1", 1, 1, "S8.00", discipline="structural")
P600 = Page("p2", "d1", 2, 2, "P600", discipline="plumbing")
S100 = Page("p3", "d1", 3, 3, "S1.00", discipline="structural")
STRUCT = 'GALV STEEL GRATING WITH 1"x1/8" BEARING BARS 24"x24"x3\'-0" DEEP SUMP PIT PAINT COLUMN'
PLUMB = 'SP-1 GOULDS ELEVATOR SUMP PUMP 1. PROVIDE WITH AQUASTAT. 2. PROVIDE WITH 36" DEEP, 24" DIAMETER SUMP BASIN, 20\' POWER CORD'


def run(*texts):
    pages = {p.sheet_number: p for p in (S800, P600, S100)}
    chunks = [Chunk(f"c{i}", pages[s].id, t, None) for i, (s, t) in enumerate(texts)]
    return pit_depth_conflicts(list(pages.values()), chunks)[0]


def test_lengths_and_readings():
    assert inches('3\'-0"') == 36 and inches('24"') == 24 and inches('10 1/2"') == 10.5
    assert [r[:3] for r in depth_readings(STRUCT)] == [("sump pit", 36, '3\'-0"')]
    assert [r[:4] for r in depth_readings(PLUMB)] == [("sump pit", 36, '36"', "")]  # ELEVATOR is a sentence away
    assert depth_readings('36" DEEP ELEVATOR SUMP BASIN')[0][3] == "ELEVATOR"
    assert [r[:3] for r in depth_readings('ELEVATOR PIT DEPTH = 5\'-6"')] == [("elevator pit", 66, '5\'-6"')]


def test_the_real_pair_agrees_and_says_nothing():
    assert run(("S8.00", STRUCT), ("P600", PLUMB)) == []


def test_two_disciplines_with_two_depths_is_one_finding():
    found = run(("S8.00", STRUCT.replace("3'-0\"", "2'-6\"")), ("P600", PLUMB))
    assert len(found) == 1
    f = found[0]
    assert f.check_type == "pit_depth_conflict" and f.facts["depths"] == ['2\'-6"', '36"']
    assert {e["sheetNumber"] for e in f.evidence} == {"S8.00", "P600"}
    assert "2'-6\" deep" in f.question and '36" deep' in f.question


def test_what_is_not_a_conflict():
    short = STRUCT.replace("3'-0\"", "2'-6\"")
    # A limit is not a depth.
    assert run(("S8.00", short), ("P600", PLUMB.replace('36" DEEP', '36" MIN DEEP'))) == []
    # Two depths on one discipline's sheets may be two pits.
    assert run(("S8.00", short), ("S1.00", STRUCT)) == []
    # One sheet printing two depths: the project has several sumps.
    assert run(("S8.00", short + ". " + STRUCT), ("P600", PLUMB)) == []
    # Under MIN_DIFF_IN apart is the same depth.
    assert run(("S8.00", STRUCT.replace("3'-0\"", "3'-1\"")), ("P600", PLUMB)) == []
    # Pits named for different uses are different pits.
    assert run(("S8.00", '2\'-6" DEEP SEWAGE SUMP PIT'), ("P600", '36" DEEP ELEVATOR SUMP BASIN')) == []
    # Two depths in one sentence: which is the pit's is unknown.
    assert run(("S8.00", '12" DEEP SUMP PIT 30" DEEP'), ("P600", PLUMB)) == []
