"""sog_thickness: a slab-on-grade thickness architectural prints and structural never
does. The real lines are 8027's (A342/A343 8", A344 4"; S101 4" and 8"), which agree."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rfi_checks import Chunk, Page  # noqa: E402
from sog_thickness import slab_thickness_conflicts, thicknesses  # noqa: E402

A342 = Page("p1", "d1", 1, 1, "A342", discipline="architectural")
S101 = Page("p2", "d1", 2, 2, "S101", discipline="structural")
ARCH = 'STRUCTURAL STEEL BEAM  -\nPOLYCARBONATE WINDOW\n8" CONCRETE SLAB ON GRADE -\nREFER TO STRUCTURAL'
STRUCT = ('9\nS201\nTYP\n8"  CONCRETE SLAB ON GRADE \nWITH 5 LBS/CU YD SYNTHETIC MACRO FIBER\n'
          '4\n4"  CONCRETE SLAB ON GRADE \nWITH 5 LBS/CU YD SYNTHETIC MACRO FIBER')


def run(arch, struct=STRUCT, ocr=False):
    chunks = [Chunk("c1", "p1", arch, None, ocr=ocr), Chunk("c2", "p2", struct, None)]
    return slab_thickness_conflicts([A342, S101], chunks)[0]


def test_reading():
    assert [t[:2] for t in thicknesses(STRUCT)] == [(8, '8"'), (4, '4"')]
    assert [t[:2] for t in thicknesses('5 1/2" THICK SLAB-ON-GRADE')] == [(5.5, '5 1/2"')]
    assert thicknesses("3'-8\" SLAB ON GRADE OVER 10 MIL VAPOR BARRIER") == []  # a height, not a thickness
    assert thicknesses("22'-8\" SLAB ON GRADE") == []
    assert thicknesses('4" CONCRETE SLAB ON GRADE\nFROST STOOP') == []  # an exterior slab
    assert [t[:2] for t in thicknesses('FROST STOOP\nTYP\n4" CONCRETE SLAB ON GRADE')] == [(4, '4"')]  # two lines up is another label


def test_the_real_set_agrees_and_says_nothing():
    assert run(ARCH) == []


def test_an_architectural_thickness_structural_never_gives_is_one_finding():
    found = run(ARCH.replace('8"', '6"'))
    assert len(found) == 1
    f = found[0]
    assert f.check_type == "slab_thickness_conflict" and f.facts["thickness"] == '6"'
    assert f.facts["structural"] == '4", 8"'
    assert {e["sheetNumber"] for e in f.evidence} == {"A342", "S101"}


def test_what_is_not_a_conflict():
    assert run(ARCH.replace('8"', '6"'), struct="SLAB ON GRADE - SEE PLAN") == []  # structural gives none
    assert run(ARCH.replace('8"', '6"'), ocr=True) == []  # OCR text never counts
    assert run(ARCH.replace('8"', '8 1/2"')) == []  # under MIN_DIFF_IN
