"""missing_schedules: a detail leaving a size to a schedule the set does not have (Madison 8981)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from rfi_checks import Chunk, Page, run_all  # noqa: E402

FILL = "\n" + "GENERAL NOTE TEXT " * 30
BASE = "WF COLUMN BASE PLATE\nPLATE THICKNESS\n(SEE COLUMN SCHEDULE)"
SHEETS = ("S-101A", "S-501", "S-541", "A-101", "A-102")


def found(details, extra="", index=SHEETS, thin=False):
    pages = [Page(id=s, document_id="d", page_number=i, combined_page_number=i, sheet_number=s,
                  discipline="structural" if s[0] == "S" else "architectural", region_text=s)
             for i, s in enumerate(SHEETS, 1)]
    text = {s: FILL for s in SHEETS}
    text["A-101"] += "\nSHEET INDEX\n" + "\n".join(f"{s} TITLE" for s in index)
    text["S-541"] += "\n" + details
    text["S-101A"] = "X" if thin else FILL + "\n" + extra
    chunks = [Chunk(id=s, page_id=s, text=t, bbox={"x": 0, "y": 0, "width": 9, "height": 9}, identifiers=()) for s, t in text.items()]
    return [f.facts["element"] for f in run_all(pages, chunks, only=["schedule_missing"])[0]]


def test_a_schedule_the_set_does_not_have():
    assert found(BASE) == ["column"]
    assert found("CONTINUOUS STRIP\nFOOTING REINFORCING\n(SEE SCHEDULE).") == ["footing"]


def test_a_schedule_somewhere_in_the_set_answers_it():
    assert found(BASE, "STEEL COLUMN SCHEDULE\nC1") == []
    assert found("FTG (SEE FOUNDATION SCHEDULE)", "CONTINUOUS FOOTING SCHEDULE") == []
    # Ray-Pec S100: the heading names it after the dash, under a title ending in AND's reach.
    assert found("SEE FOOTING SCHEDULE", "FOUNDATION AND FRAMING PLAN\nSCHEDULE - SPREAD FOOTING") == []
    # Another pointer is no schedule.
    assert found(BASE, "BASE PLATE PER COLUMN SCHEDULE") == ["column"]


def test_a_mark_legend_and_a_neighbours_words_say_nothing():
    assert found("CONCRETE PIER MARK,\nREFER TO CONCRETE\nPIER SCHEDULE") == []
    assert found("COLUMN FOOTING MARK (SEE FOUNDATION SCHEDULE)") == []
    assert found("WF BEAM (SEE SCHEDULE)") == []


def test_silent_when_the_schedule_may_be_elsewhere():
    assert found(BASE, index=(*SHEETS, "S-601")) == []   # a structural sheet not uploaded
    assert found(BASE, index=()) == []                   # no sheet index
    assert found(BASE, thin=True) == []                  # a sheet whose text was not read


def test_a_legend_saying_what_a_symbol_indicates_is_no_call_for_a_schedule():
    """VA Providence S1.1 note 11, with no lintel drawn on any plan."""
    assert found("- INDICATES CMU LINTEL LOCATION, SEE LINTEL SCHEDULE.") == []
    assert found("- INDICATES CMU LINTEL BEAM. SEE\nCMU LINTEL SCHEDULE. (PLAN VIEW)") == []
    assert found("LINTEL OVER DOOR, SEE LINTEL SCHEDULE") == ["lintel"]
