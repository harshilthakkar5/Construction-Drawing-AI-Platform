"""toppings: a concrete topping the architect refers to structural with another
thickness or material (Madison 9361 A0000-1, Madison 9782 Ops A308)."""

import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import toppings as tp  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

LABEL = ("CONCRETE TOPPING,", "REFER TO STRUCTURAL")


def _assembly(printed='4"', layer=36.0):
    """A split slab at 1 1/2" = 1'-0" (9 pt an inch): topping over board insulation."""
    page = fitz.open().new_page(width=700, height=500)
    for i, text in enumerate(LABEL):
        page.insert_text((60, 100 + 11 * i), text, fontsize=9)
    page.insert_text((60, 140), "BOARD INSULATION", fontsize=9)
    right = 60 + fitz.get_text_length(LABEL[0], fontsize=9)
    top, under = 160.0, 160.0 + layer
    for a, b in (((right + 4, 97), (200, 97)), ((200, 97), (225, top - 2)), ((250, top), (500, top)),
                 ((222, top), (500, top)), ((222, under), (500, under)), ((222, under + 31.5), (500, under + 31.5))):
        page.draw_line(a, b)
    page.insert_text((200, (top + under) / 2 + 4), printed, fontsize=9, rotate=90)
    page.insert_text((200, under + 24), '3 1/2"', fontsize=9, rotate=90)
    return page


def _found(arch, struct, page=None, reviewed=("a", "s")):
    pages = [Page("a", "x", 1, 1, "A0.1", "A0.1", "architectural"), Page("s", "x", 2, 2, "S1.1", "S1.1", "structural")]
    chunks = [Chunk("c", "a", arch, None), Chunk("d", "s", struct, None)]
    return tp.findings([p for p in pages if p.id in reviewed], chunks, lambda d, n: page, every=pages)


def test_a_dimensioned_topping_structure_calls_another_thickness():
    for reviewed in (("a",), ("s",)):
        (f,), notes = _found("\n".join(LABEL), '3 1/2" CONCRETE\nTOPPING SLAB\n8" CONCRETE TOPPING', _assembly(), reviewed)
        assert notes == [] and f.facts == {"thickness": '4"', "structural": '3 1/2" and 8"'}
        assert [e["sheetNumber"] for e in f.evidence] == ["A0.1", "S1.1"]


def test_structure_prints_that_thickness_or_none():
    assert _found("\n".join(LABEL), '4" CONCRETE TOPPING', _assembly()) == ([], [])
    assert _found("\n".join(LABEL), '12" PLANK W/4" TOPPING', _assembly()) == ([], [])
    assert _found("\n".join(LABEL), "CONCRETE TOPPING", _assembly()) == ([], [])


def test_a_dimension_not_true_to_the_layer_is_not_read():
    # 4" printed on a layer drawn 5" thick at every standard scale: it is not this layer's
    assert _found("\n".join(LABEL), '3 1/2" CONCRETE TOPPING', _assembly(layer=45.0)) == ([], [])


def test_a_thickness_in_the_note_itself():
    (f,), _ = _found('2" CONCRETE TOPPING, SEE STRUCTURAL', '3" BONDED CONCRETE TOPPING')
    assert f.facts["thickness"] == '2"'
    # no word that it is structure's topping: it may be another one
    assert _found('2" CONCRETE TOPPING', '3" BONDED CONCRETE TOPPING') == ([], [])


def test_gypsum_against_concrete():
    note = '3" GYPCRETE TOPPING, SEE\nSTRUCTURAL PLANS'
    (f,), _ = _found(note, 'PC-1\n12"\n3" BONDED\nCONCRETE TOPPING')
    assert "topping material" in f.question and '3" BONDED' in f.question
    assert _found(note, "CONCRETE TOPPING\nGYPCRETE TOPPING PER ARCH") == ([], [])
    assert _found(note, "PRECAST PLANK") == ([], [])
    assert _found("INFILL OPEN ENDS OF PLANK WITH GYPCRETE", "CONCRETE TOPPING") == ([], [])
