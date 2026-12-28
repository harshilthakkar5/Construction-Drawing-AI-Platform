"""stairs: concrete steps no sheet details, and a flight whose risers do not
add up (Madison 9358 AS1.2 and A3.5)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import stairs  # noqa: E402
from rfi_checks import Chunk, Page, run_all  # noqa: E402

FILLER = "TYPICAL SIDEWALK SECTION DETAIL. " * 20


def _found(note, civil=FILLER, structural=FILLER):
    pages = [Page("a", "d", 1, 1, "A101", "", "architectural"), Page("c", "d", 2, 2, "C100", "", "civil"),
             Page("s", "d", 3, 3, "S100", "", "structural")]
    chunks = [Chunk("1", "a", note, None), Chunk("2", "c", civil, None), Chunk("3", "s", structural, None)]
    return run_all(pages, chunks, only=["stair_gap"])[0]


def test_steps_sent_to_a_discipline_that_never_mentions_them():
    (f,) = _found("CAST IN PLACE \nCONCRETE STEPS\n- SEE CIVIL", structural=FILLER + "TYPICAL STOOP")
    assert f.facts == {"sheet": "A101", "sentTo": "civil"} and f.evidence[0]["sheetNumber"] == "A101"
    (f,) = _found("CIP CONCRETE STAIR")  # points nowhere, and neither sheet has it
    assert f.facts["sentTo"] == "civil or structural"


@pytest.mark.parametrize("note, civil, structural", [
    ("CAST IN PLACE CONCRETE STEPS - SEE CIVIL", FILLER + "CONCRETE STEPS DETAIL", FILLER),
    ("CAST IN PLACE CONCRETE STEPS - SEE CIVIL", "C100", FILLER),       # its text was not read
    ("CAST IN PLACE CONCRETE STEPS", FILLER, FILLER + "TYPICAL STOOP"),
    ("CONCRETE STEPS\nSTEEL RISERS AND STAIR PANS", FILLER, FILLER),    # 8027 A102: a pan stair
])
def test_steps_that_are_detailed_or_not_concrete_say_nothing(note, civil, structural):
    assert _found(note, civil, structural) == []


def test_a_flight_must_add_up():
    (f,) = _found('8 RISERS @ 7" = 4\' - 5"\n16 RISERS @ 7" = 9\' - 7"')
    assert f.facts == {"sheet": "A101", "flights": 2} and '16 x 7" is 9\'-4"' in f.question
    # Right, a riser rounded to the quarter inch, and one with no total.
    assert _found('16 RISERS @ 7" = 9\' - 4"\n(20) RISERS @ 6 3/4" = 11\'-4"\n15 TREADS @ 11" EACH') == []
    assert stairs.flights('15 TREADS @ 11" EACH = 13\'-6"')[0][:2] == (15, "TREADS")
