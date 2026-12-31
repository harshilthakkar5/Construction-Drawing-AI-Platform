"""two_values: one concrete element given two values on two sheets. The positive
shapes are Port Authority PAT-784.219 bidder questions (trench drain 4000 vs 5000 psi,
housekeeping pad 6" vs 4"); the negatives are the five local bid sets' own text."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rfi_checks import Chunk, Page  # noqa: E402
from two_values import element_value_conflicts, readings  # noqa: E402


def _page(pid, sheet, discipline):
    return Page(pid, "d", 1, 1, sheet, discipline=discipline)


def _run(*sheets):
    pages, chunks = [], []
    for i, (sheet, discipline, text) in enumerate(sheets):
        pages.append(_page(f"p{i}", sheet, discipline))
        chunks.append(Chunk(f"c{i}", f"p{i}", text, None))
    return element_value_conflicts(pages, chunks)[0]


def test_reads_a_value_only_beside_its_element():
    got = {(k, e, v) for k, e, v, *_ in readings(
        "MINIMUM 28 DAY COMPRESSIVE STRENGTH (F'C) FOOTINGS 4,000 PSI PIERS, WALLS 4,000 PSI "
        "SLAB-ON-GRADE (INTERIOR) 3,500 PSI SLAB-ON-GRADE (EXTERIOR) 4,500 PSI\n"
        "GARAGE SLAB: 9\" CONCRETE SLAB-ON-GROUND (F'C=4,000 PSI) W/ 6X6 WWF\n"
        "4\" THICK HOUSEKEEPING PAD, SEE 17/S501\n2\" RIGID INSULATION ALL AROUND SLAB PERIMETER")}
    assert got == {
        ("strength", "footings", 4000), ("strength", "foundation walls", 4000),
        ("strength", "slab on grade (interior)", 3500), ("strength", "slab on grade (exterior)", 4500),
        ("strength", "slab on grade", 4000), ("pad", "housekeeping pads", 4),
        ("insulation", "slab edge insulation", 2),
    }


def test_limits_masonry_and_lengths_are_not_values():
    assert readings(
        "GROUT FOR MASONRY 2000 PSI\nCMU WALLS 3,000 PSI\nSTRUCTURAL STEEL 50,000 PSI\n"
        "PAD SHALL EXTEND MINIMUM 6\" BEYOND EQUIPMENT\nHOUSEKEEPING PAD 4\" MIN.\n"
        "3'-6\" HOUSEKEEPING PAD\nFOOTINGS 3000 PSI MIN") == []


def test_trench_drain_strength_on_two_sheets_is_raised():
    found = _run(("S100", "structural", "24\"x24\"x2'-6\" DEEP SUMP PIT\nTRENCH DRAIN 4000 PSI CONCRETE ENCASEMENT\nFOOTINGS"),
                 ("C706", "civil", "TRENCH DRAIN - CONCRETE 5,000 PSI"))
    # The quote is the drawing's own line, never a window cut mid-word into its neighbours.
    assert found[0].evidence[0]["quote"] == "TRENCH DRAIN 4000 PSI CONCRETE ENCASEMENT"
    assert [f.facts["values"] for f in found] == [["4000 PSI", "5,000 PSI"]]
    assert found[0].facts["sheets"] == ["S100", "C706"]
    assert found[0].confidence == "medium"


def test_pad_thickness_across_disciplines_is_raised_within_one_is_not():
    assert len(_run(("A511", "architectural", "6\" CONCRETE HOUSEKEEPING PAD"),
                    ("S303", "structural", "4\" THICK HOUSEKEEPING PAD, SEE DETAIL"))) == 1
    # One engineer, two pads (9782 Ops S101A vault pad, S201 mezzanine units).
    assert _run(("S101A", "structural", "4\" THICK HOUSEKEEPING PAD, SEE 17/S501"),
                ("S201", "structural", "6\" THICK HOUSEKEEPING PAD, SEE MECHANICAL DWGS")) == []


def test_agreement_several_values_or_qualifiers_say_nothing():
    assert _run(("S001", "structural", "SLABS ON GRADE 4000 PSI"),
                ("S101", "structural", "6\" CONCRETE SLAB-ON-GROUND (F'C=4,000 PSI)")) == []
    # INTERIOR and EXTERIOR are two elements.
    assert _run(("S001", "structural", "SLAB-ON-GRADE (INTERIOR) 3,500 PSI"),
                ("S101", "structural", "SLAB-ON-GRADE (EXTERIOR) 4,500 PSI")) == []
    # One sheet printing two strengths: the project has several such slabs.
    assert _run(("S001", "structural", "SLAB ON GRADE 3500 PSI\nSLAB ON GRADE 4500 PSI"),
                ("S101", "structural", "SLAB ON GRADE 4000 PSI")) == []
    # Three values is not a two-way disagreement.
    assert _run(("S1", "structural", "FOOTINGS 3000 PSI"), ("S2", "structural", "FOOTINGS 4000 PSI"),
                ("S3", "structural", "FOOTINGS 5000 PSI")) == []


def test_ocr_text_never_counts():
    pages = [_page("p0", "S100", "structural"), _page("p1", "C706", "civil")]
    chunks = [Chunk("c0", "p0", "TRENCH DRAIN 4000 PSI", None),
              Chunk("c1", "p1", "TRENCH DRAIN 5000 PSI", None, ocr=True)]
    assert element_value_conflicts(pages, chunks)[0] == []


def test_reads_concrete_on_metal_deck_only_when_the_note_says_which_thickness():
    from two_values import deck_readings
    # 9358 S1.2A's own note, wrapped notes, and an explicit total before the deck.
    assert [r[:3] for r in deck_readings(
        "1. 3\" CONCRETE ON TOP OF 1.5VL20 FOR A TOTAL OF 4.5\" THICKNESS. REINFORCE")] == [(1.5, 3, 4.5)]
    assert [r[:3] for r in deck_readings(
        "3 1/4\" LW CONCRETE ON\n3\" COMPOSITE METAL DECK (6 1/4\" TOTAL)")] == [(3, 3.25, 6.25)]
    assert [r[:3] for r in deck_readings("5\" TOTAL SLAB ON 2\" COMPOSITE DECK")] == [(2, None, 5)]
    # "6\" SLAB ON 1 1/2\" DECK": total or concrete above the flutes? Not said, not read.
    assert deck_readings("6\" SLAB ON 1 1/2\" 18 GA COMP. FLOOR DECK.") == []
    assert deck_readings("2\" LW INSULATING CONCRETE FILL ON 1 1/2\" METAL DECK") == []


def test_a_deck_note_whose_parts_do_not_add_up_is_raised_once():
    found = _run(
        ("S-001", "structural", "3\" NW CONC ON 2\" COMPOSITE DECK, TOTAL THICKNESS 5 1/2\""),
        ("S-201", "structural", "3\" NW CONC ON 2\" COMPOSITE DECK, TOTAL THICKNESS 5 1/2\""),
    )
    assert len(found) == 1
    assert found[0].subject == ('Slab on 2" deck: 3" concrete plus the deck is 5", the note says 5 1/2" total')
    # A note that adds up says nothing.
    assert _run(("S-001", "structural", "3\" NW CONC ON 2\" DECK, TOTAL THICKNESS 5\"")) == []


def test_deck_slab_totals_disagreeing_between_disciplines():
    found = _run(
        ("S-001", "structural", "3 1/4\" LW CONCRETE ON 3\" COMPOSITE DECK (6 1/4\" TOTAL)"),
        ("A-501", "architectural", "6 1/2\" TOTAL SLAB ON 3\" COMPOSITE DECK"),
    )
    assert [f.facts["values"] for f in found] == [['6 1/4"', '6 1/2"']]
    # One engineer printing two totals is two slabs, as for pads.
    assert _run(
        ("S-001", "structural", "3 1/4\" LW CONCRETE ON 3\" COMPOSITE DECK (6 1/4\" TOTAL)"),
        ("S-201", "structural", "6 1/2\" TOTAL SLAB ON 3\" COMPOSITE DECK"),
    ) == []


def test_a_mat_is_read_in_inches_or_feet_and_one_engineers_two_thicknesses_are_two_zones():
    found = _run(("S100", "structural", "60\" THICK MAT FOUNDATION\n#9 BOTTOM BARS"),
                 ("A301", "architectural", "4'-0\" CONCRETE MAT SLAB, SEE STRUCTURAL"))
    assert [f.facts["values"] for f in found] == [["4'-0\"", '60"']]
    # 9361 S1000-A prints both; two plans of one engineer printing one each are the same thing.
    assert _run(("S100A", "structural", "60\" THICK MAT FOUNDATION"), ("S100B", "structural", "84\" THICK MAT FOUNDATION"),
                ("A301", "architectural", "84\" THICK MAT FOUNDATION")) == []


def test_the_layers_under_the_slab():
    # 9782 Ops prints both sides like this, and they agree.
    arch = "INSULATED SLAB ON GRADE\nOVER 10 MIL VAPOR\nBARRIER, SEE STRUCTURAL"
    plan = "9\" CONCRETE SLAB-ON-GROUND W/\n6X6 WWF ON {} MIL POLYETHYLENE\nVAPOR BARRIER ON {}\" COMPACTED\nGRANULAR BASE"
    assert _run(("S101B", "structural", plan.format(10, 6)), ("A307", "architectural", arch)) == []
    found = _run(("S101B", "structural", plan.format(15, 6)), ("A307", "architectural", arch))
    assert [f.facts["values"] for f in found] == [["10 mil", "15 mil"]]
    assert found[0].subject == "Vapor retarder under the slab thickness: 10 mil on A307, 15 mil on S101B"
    # The base and a mud slab, between two disciplines only.
    detail = "4\" CONCRETE SLAB\nON GRADE\n6\" GRANULAR FILL\nVAPOR BARRIER"
    assert [f.facts["values"] for f in _run(("S101", "structural", plan.format(10, 4)), ("A341", "architectural", detail))] == [['4"', '6"']]
    assert _run(("S101", "structural", plan.format(10, 4)), ("S102", "structural", detail)) == []
    assert len(_run(("S201", "structural", "3\" MUD SLAB"), ("A501", "architectural", "2\" CONCRETE MUD MAT, SEE WATERPROOFING"))) == 1


def test_a_roofs_retarder_a_walks_base_and_a_minimum_are_not_the_slabs():
    assert readings("POLYISOCYANURATE INSULATION\n15 MIL VAPOR BARRIER\nCLT DECK; SEE STRUCTURAL") == []
    assert readings("4\" CONCRETE SIDEWALK SLAB ON 6\" CRUSHED STONE BASE") == []
    assert readings("A 10-MIL. (MIN.) POLYETHYLENE VAPOR BARRIER UNDER ALL SLABS ON GRADE") == []
    assert readings("SLAB ON GROUND ON A MINIMUM OF 6\" OF CRUSHED STONE OR GRANULAR FILL") == []
    # VA Lexington C002's asphalt section, beside "SUBGRADE COMPACTION".
    assert readings("SUBGRADE COMPACTION, REFERENCE KYTC\nSTANDARD SPECIFICATIONS\n8\" AGGREGATE BASE\n2\" ASPHALT CONCRETE") == []


def test_a_concrete_retaining_wall_the_civil_drawings_build_of_block():
    # Madison 9086: bidders asked "What are the retaining walls built from?".
    arch = "SLOPED CONCRETE\nRETAINING WALL - SEE\nCIVIL AND STRUCTURAL"
    (f,) = _run(("A101", "architectural", arch), ("C500", "civil", "MODULAR RETAINING WALL\nPAVEMENT SECTIONS"))
    assert f.subject == "Retaining walls material: CONCRETE on A101, MODULAR on C500"
    # Not sent to civil, or being removed: another wall may be meant. A block wall is one wall, not two.
    for other in ("CONCRETE RETAINING WALL", "REMOVE CONCRETE RETAINING WALL, SEE CIVIL",
                  "CONCRETE BLOCK RETAINING WALL, SEE CIVIL", "RETAINING WALL - SEE CIVIL"):
        assert _run(("A101", "architectural", other), ("C500", "civil", "MODULAR RETAINING WALL")) == []


def test_the_finish_of_exposed_block_walls():
    """Madison 9740: S102 calls for glazed block, A101 for burnished."""
    s = ("S102", "structural", "ALL CMU SURFACES EXPOSED TO VIEW ARE GLAZED FACE.\n8\" CMU WALL - GLAZED")
    a = ("A101", "architectural", "ALL CMU SURFACES EXPOSED TO VIEW SHALL BE BURNISHED FACED UNITS.")
    found = _run(s, a)
    assert [f.facts["values"] for f in found] == [["GLAZED", "BURNISHED"]]
    # The architect uses both, a glazed door in block is no finish, and a cover sheet's legend calls for none.
    assert _run(s, a, ("A102", "architectural", "GLAZED CMU")) == []
    assert _run(a, ("S1", "structural", "GLAZED HOLLOW METAL JAMB @ MASONRY")) == []
    assert _run(a, ("G001", "general", "GLAZED CMU")) == []


def test_the_soil_treatment_under_walks():
    """Cooper ISD's bidders: A100 wants lime under the sidewalks, C104 chemical injection under all flatwork."""
    a = ("A100", "architectural", "12.  ALL SIDEWALKS WIDER THAN 5' SHALL HAVE LIME STABILIZED\nSUBGRADE PER SPEC.")
    c = ("C104", "civil", "PROVIDE CHEMICAL INJECTION FOR ALL FLATWORK\nSUBGRADE.")
    (f,) = _run(a, c)
    assert f.facts["values"] == ["LIME STABILIZED", "CHEMICAL INJECTION"]
    # Another surface, another sentence, or a mixer's injection port says nothing about the walks.
    for other in ("CHEMICAL INJECTION FOR BUILDING PAD", "LIME STABILIZED SUBGRADE AT FIRE LANE. SIDEWALKS BY OTHERS",
                  "STATIC MIXER w/ CHEMICAL INJECTION PORTS", "ALL SIDEWALKS SHALL HAVE LIME STABILIZED SUBGRADE"):
        assert _run(a, ("C104", "civil", other)) == []


def test_a_detail_of_weaker_concrete_than_the_notes_give_for_all():
    """Weldon Spring S-001 and S-301."""
    notes = ("S-001", "structural", "MINIMUM CONCRETE COMPRESSIVE STRENGTH SHALL BE 5,000 PSI IN 28 DAYS FOR ALL NORMAL\nWEIGHT CONCRETE.")
    weak = ("S-301", "structural", "4000 PSI CONCRETE\nSLAB-ON-GRADE")
    found = _run(notes, weak)
    assert [f.facts["values"] for f in found] == [["5,000 PSI", "4000 PSI"]]
    assert _run(notes, ("S-301", "structural", "5000 PSI CONCRETE\nSLAB-ON-GRADE")) == []
    # One strength for ALL footings says nothing of a slab; civil's own concrete is not structure's.
    assert _run(("S-001", "structural", "CONCRETE COMPRESSIVE STRENGTH SHALL BE 5,000 PSI FOR ALL CONCRETE FOOTINGS."), weak) == []
    assert _run(notes, ("C-501", "civil", "4000 PSI CONCRETE CURB")) == []
