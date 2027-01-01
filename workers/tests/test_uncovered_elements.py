"""no_detail and datums: concrete items no sheet sizes (Madison 9358, 8027, 9782 Parks), and the
project's zero tied to the site two ways (Madison 9502 P201)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import datums  # noqa: E402
import no_detail  # noqa: E402
import rfi_review  # noqa: E402
from rfi_checks import Chunk, Page, run_all  # noqa: E402

FILLER = "TYPICAL FOOTING SECTION SHOWN HERE. " * 20
SHEETS = {"A101": "architectural", "S100": "structural", "M301": "mechanical", "C400": "civil", "A201": "architectural"}


def _run(check, ocr=(), **said):
    pages = [Page(s, "d", n, n, s, "", d) for n, (s, d) in enumerate(SHEETS.items(), 1)]
    chunks = [Chunk(s, s, ("" if check == datums.CHECK else FILLER) + "\n" + said.get(s, ""), None, ocr=s in ocr) for s in SHEETS]
    return run_all(pages, chunks, only={check})[0]


def test_bollards_with_no_footing_anywhere():
    (f,) = _run(no_detail.CHECK, A101='2 4" CONCRETE FILLED BOLLARD. PAINTED YELLOW\n3 8" CONCRETE FILLED BOLLARD. PAINTED YELLOW')
    assert f.facts["item"] == "bollards" and f.evidence[0]["sheetNumber"] == "A101" and len(f.evidence) == 1


def test_pads_each_trade_leaves_to_the_other():
    (f,) = _run(no_detail.CHECK, M301="REFER TO ARCHITECTURAL PLANS FOR HOUSEKEEPING PAD DETAILS.",
                A101="GC TO PROVIDE CONCRETE EQUIPMENT PADS/CURBS AS REQUIRED.")
    assert f.facts == {"item": "equipment pads", "sheets": ["M301", "A101"], "sentTo": "architectural"}
    assert "leaves the detail to the architectural drawings" in f.question


@pytest.mark.parametrize("said", [
    {"A101": "CONCRETE FILLED BOLLARD", "S100": 'BOLLARD, TYP. SEE DETAIL 19/S501'},          # structural has it
    {"A101": "CONCRETE FILLED BOLLARD", "A201": '1" = 1\'-0"\nA1 BOLLARD DETAIL'},             # titled
    {"A101": 'PIPE BOLLARD 3\'-6" HIGH, SURFACE ANCHORED'},
    {"A101": "EXISTING CONCRETE FILLED BOLLARD TO REMAIN"},
    {"C400": "EX GENERATOR PAD"},                                                            # 9289 C 102
    {"M301": "HOUSEKEEPING PAD (TYP)", "A201": '4" CONCRETE PAD BY GC'},
    {"M301": "HOUSEKEEPING PAD, SEE 17/S501"},
    # Blue Ridge E002 sends it to a detail sheet.
    {"M301": "GND LOOP AROUND GENERATOR PAD.", "C400": "GENERATOR AND PAD PER PROJECT\nMANUAL AND DETAILS PER DRAWING E.502"},
    # VA Lexington C300 sends it to a discipline that is not in the project.
    {"C400": "LIGHT POLES ARE SHOWN FOR COORDINATION PURPOSES\nONLY.  SEE ELECTRICAL/PHOTOMETRIC PLAN FOR DETAILS."},
    {"C100": "LS\nLIFT STATION\nLP\nLIGHT POLE\nLB."},                                        # Cooper ISD's abbreviations
    {"C100": "SATELLITE DISH\nANTENNA\nFLAG POLE\nYARD DRAIN\nHUB/TACK"},                    # and its symbols
    {"C001": "BENCH MARK\nCONTROL POINT\nSATELLITE DISH\nFLAG POLE\nSOIL BORINGS\nMONITORING WELL"},  # Solon's survey symbols
    {"A101": "EXISTING FLAGPOLE\nEXISTING LIGHT POLE", "C102": "BENCH\nFLAGPOLE"},           # Weldon Spring: one flagpole a site
    {"C200": "LIGHT POLE\nLIMITS OF DISTURBANCE", "A101": "ES-303 SITE LIGHTING DETAILS"},             # Jennie Dean: the base is a picture on ES-303
    {"L100": "TREES A MINIMUM 10 FEET FROM ANY LIGHT POLE AS MEASURED FROM TRUNK"},
    {"M301": "COORDINATE GENERATOR SIZE AND\nGENERATOR PAD SIZE AND LOCATION WITH APPROVED\nSHOP DRAWINGS"},  # 7952 E-400
    {"A101": "THICKENED CONCRETE SLAB,\nSEE STRUCTURAL DRAWINGS", "S100": "THICKENED SLAB AT CMU WALLS"},
    {"A101": "THICKENED SLAB AT STAIR, SEE 5/A201"},
    {"M301": "COORDINATE WITH LAYOUT OF EQUIPMENT PADS, PIPING, DUCTWORK"},
    {"M301": "RUN CABLE THRU HDPE INNERDUCT TO LIGHT POLE. LEAVE 40 FEET"},                     # 9086 Q601
    {"C400": 'DUMPSTER ENCLOSURE AREA WITH 6" DEPTH CONCRETE PAD, SEE DETAIL ON SHEET C 601'},
])
def test_an_item_sized_somewhere_or_not_new_says_nothing(said):
    assert _run(no_detail.CHECK, **said) == []


def test_a_thickened_slab_left_to_a_structure_that_draws_none():
    (f,) = _run(no_detail.CHECK, A101="STEEL STAIR AND RAILING, PAINTED\nTHICKENED CONCRETE SLAB,\nSEE STRUCTURAL DRAWINGS")  # 7528 A-521
    assert f.facts["item"] == "thickened slab" and f.facts["sentTo"] == "structural"
    assert rfi_review.mark_is_element(f, {"name": "Slab thickenings"})


def test_silence_is_not_claimed_over_sheets_that_were_not_read():
    page = lambda s, d, n: Page(s, "d", n, n, s, "", d)
    pages = [page("A101", "architectural", 1), page("S100", "structural", 2)]
    call = Chunk("a", "A101", FILLER + "CONCRETE FILLED BOLLARD", None)
    assert no_detail.items_without_detail(pages, [call, Chunk("s", "S100", FILLER, None)])[0]
    assert no_detail.items_without_detail(pages, [call, Chunk("s", "S100", "S100", None)])[0] == []
    # Words read by OCR answer, and never raise.
    sized = Chunk("s", "S100", FILLER + "BOLLARD", None, ocr=True)
    assert no_detail.items_without_detail(pages, [call, sized])[0] == []


def test_an_item_belongs_to_its_own_element():
    (f,) = _run(no_detail.CHECK, A101="CONCRETE FILLED BOLLARD")
    assert rfi_review.mark_is_element(f, {"name": "Bollards (concrete-filled)"})
    assert not rfi_review.mark_is_element(f, {"name": "Housekeeping / equipment pads"})


def test_one_sheet_mixing_two_project_zeros():
    said = {"A101": "9. CIVIL ELEVATION: 100'-0\" = 862.00'", "C400": "PROPOSED BUILDING ADDITION FFE: 862.00",
            "M301": "ARCHITECTURAL FFE: 0.00'\nCIVIL FFE: 862.00'\nARCH IE: 97.61'\nCIVIL IE: 859.61'"}
    (f,) = _run(datums.CHECK, **said)
    assert f.facts == {"values": ["100.00' = 862.00'", "0.00' = 862.00'"], "sheets": ["A101", "M301"]}
    assert _run(datums.CHECK, ocr={"M301"}, **said) == []


@pytest.mark.parametrize("a, b, fires", [
    ("100'-0\" = 862.00'", "100'-0\" = CIVIL 862'-0\"", False),
    ("100'-0\" = 866.25'", "ELEVATION OF (+ 0' - 0\") WHICH IS EQUAL TO CIVIL ELEVATION OF (866.25')", False),  # two conventions
    ("100'-0\" = 862.00'", "101'-0\" = 862.00'", True),
    ("100'-0\" = 862.00'", "100'-0\" = 862.50'", True),
    ("100'-0\" = 862.00'", "T/WALL = 100'-0\"", False),
    ("BLDG A 100'-0\" = 862.00'  BLDG B 100'-0\" = 858.00'", "BLDG A 100'-0\" = 862.00'", False),
])
def test_two_notes_tying_the_same_floor(a, b, fires):
    assert bool(_run(datums.CHECK, A101=a, S100=b)) is fires


def test_civils_own_floor_against_the_note():
    assert _run(datums.CHECK, A101="100'-0\" = 862.00'", C400="FFE: 861.50")
    assert _run(datums.CHECK, A101="100'-0\" = 862.00'", C400="FFE: 862.00")  == []
    assert _run(datums.CHECK, A101="100'-0\" = 862.00'", C400="FFE: 861.50\nFFE: 858.00") == []  # several buildings


@pytest.mark.parametrize("extra, fires", [
    ({}, True),
    ({"C400": "FF: 976.00\nFF: 971.50"}, False),                           # two buildings
    ({"A101": "FIRST FLOOR 100'-0\"  FIN. FLOOR ELEVATION 976.00' = 100'-0\""}, False),   # the addendum's note
    ({"S100": "TOP OF SLAB 100'-0\"\nSITE ELEV 976.0"}, False),            # the value is on a building sheet
    ({"A201": "FIRST FLOOR"}, False),                                      # too few sheets to call it the datum
    ({"C400": "FF: 976.00\nBUILDING 100'-0\""}, False),
])
def test_a_floor_no_sheet_ties_to_the_site(extra, fires):
    said = {"C400": "FF: 976.00\nBASIN", "A101": "FIRST FLOOR 100'-0\"", "S100": "TOP OF SLAB 100'-0\"", "A201": "FIRST FLOOR 100'-0\""}
    found = _run(datums.CHECK, **{**said, **extra})
    assert bool(found) is fires
    if fires:
        assert [e["sheetNumber"] for e in found[0].evidence] == ["C400", "S100"] and "976.00'" in found[0].question
    assert _run(datums.CHECK, ocr={"C400"}, **said) == []
