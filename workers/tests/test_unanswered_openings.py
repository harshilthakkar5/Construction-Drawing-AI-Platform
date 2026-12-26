"""Four checks built from bidder questions the app had missed: parapets (navy tower Q30, Q31),
wide_openings (navy tower Q53), section_extents (Madison 9361, Add. 2 Q30) and roof_plans
(9361, Add. 1 Q8)."""

import os
import sys

import fitz
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import parapets  # noqa: E402
import review_aids  # noqa: E402
import rfi_review  # noqa: E402
import roof_plans  # noqa: E402
import section_extents as sx  # noqa: E402
import wide_openings as wo  # noqa: E402
from rfi_checks import Chunk, Page, run_all  # noqa: E402


def _page(n, sheet, discipline):
    return Page(sheet, "d", n, n, sheet, "", discipline)


def _chunk(p, text, ocr=False):
    return Chunk("c" + p.id, p.id, text, {"x": 0, "y": 0, "width": 9, "height": 9}, ocr=ocr)


# --- parapets ----------------------------------------------------------------

def _detail(page, x, title, notes):
    for i, note in enumerate(notes):
        page.insert_text((x + 40, 100 + 14 * i), note, fontsize=8)
    page.insert_text((x, 300), "A1" if x < 300 else "A2", fontsize=12)
    page.insert_text((x + 30, 298), title, fontsize=10)
    page.insert_text((x + 30, 309), '1 1/2" = 1\'-0"', fontsize=8)


BLOCK = ['8" CMU', "BOND BEAM", "METAL DECK"]


def _parapets(notes=BLOCK, structural="ROOF FRAMING PLAN", ocr=False):
    doc = fitz.open()
    doc.new_page(width=800, height=400)
    _detail(doc[0], 40, "PARAPET AT PATIO", notes)
    _detail(doc[0], 420, "PARAPET AT ENTRY", ['6" METAL STUDS'])
    a, s = _page(1, "A-522", "architectural"), _page(2, "S-114", "structural")
    return parapets.findings([a, s], [_chunk(a, doc[0].get_text()), _chunk(s, structural, ocr)],
                             lambda d, n: doc[0] if n == 1 else None)[0]


def test_a_cmu_parapet_on_deck_that_structure_never_mentions():
    (f,) = _parapets()
    assert f.facts["details"] == ["A1/A-522"] and "A2/A-522 builds its parapet of metal studs" in f.question
    assert f.evidence[0]["bbox"]["width"] < 400


@pytest.mark.parametrize("kw", [
    {"structural": "ROOF FRAMING PLAN\nCMU PARAPET, SEE 4/S-501"},
    {"structural": "ROOF FRAMING PLAN\nCMU PARAPET, SEE 4/S-501", "ocr": True},  # OCR may answer
    {"notes": ['8" CMU', "BOND BEAM"]},                                          # carried up from a wall below
    {"notes": ['6" METAL STUDS', "METAL DECK"]},
])
def test_a_parapet_structure_has_or_that_is_not_block_on_deck(kw):
    assert _parapets(**kw) == []


def test_a_typical_note_or_load_table_is_not_a_parapet_structure_draws():
    assert not parapets.structure_shows("PROVIDE CONTINUOUS BOND BEAM AT TOP OF PARAPETS")
    assert not parapets.structure_shows("WIND PRESSURE ZONES: PARAPET 45 PSF")
    assert parapets.structure_shows("PARAPET WALL, SEE ARCH")


# --- brick over wide glazing ---------------------------------------------------

LINTELS = 'BRICK LINTEL SCHEDULE\n0\'-0" TO 4\'-0" L4X4\n8\'-0" TO 12\'-0" L6X4'


def _glazing(width='43\' - 8 1/2"', structural=LINTELS, elevation="BUILDING ELEVATION - NORTH\nFACE BRICK\nCURTAIN WALL", ocr=False):
    doc = fitz.open()
    page = doc.new_page(width=800, height=400)
    for x, y, text in ((320, 100, width), (320, 300, "CW1"), (290, 340, '1/4" = 1\'-0"'), (100, 380, "CURTAIN WALL TYPES"), (320, 60, '9\' - 0"')):
        page.insert_text((x - 3 * len(text), y), text, fontsize=9)
    t, e, s = _page(1, "A-604", "architectural"), _page(2, "A-201", "architectural"), _page(3, "S-512", "structural")
    return wo.findings([t, e, s], [_chunk(t, page.get_text()), _chunk(e, elevation), _chunk(s, structural, ocr)],
                       lambda d, n: page if n == 1 else None)[0]


def test_brick_over_a_curtain_wall_wider_than_every_lintel():
    (f,) = _glazing()
    assert f.facts == {"openings": ["CW1"], "largestLintel": "12'-0\""} and f.confidence == "low"
    assert {e["sheetNumber"] for e in f.evidence} == {"A-604", "S-512", "A-201"}


@pytest.mark.parametrize("kw", [
    {"width": '11\' - 6"'},
    {"structural": LINTELS + "\nTYP AT BRICK OVER GLAZING, 6/S4000"},
    {"structural": "GENERAL NOTES"},
    {"elevation": "BUILDING ELEVATION - NORTH\nMETAL PANEL\nCURTAIN WALL"},
    {"ocr": True},
])
def test_an_opening_the_lintels_cover_or_structure_speaks_of(kw):
    assert _glazing(**kw) == []


# --- extent of two sections ------------------------------------------------------

PPF, Y = 9.0, 200


def _walls(gap=False, side=False):
    """A 100 ft wall 1 ft thick along y = 200, at the render's 2 px a point."""
    img = np.full((800, 2400), 255, np.uint8)
    for y in (Y, Y + PPF):
        img[int(y * 2), 200:2000] = 0
    if gap:
        img[:, 900:1200] = 255
    if side:
        for x in (500, 509):
            img[2 * Y - 300:2 * Y, 2 * x] = 0
    return img


def _cuts(a=("5", 200), b=("4", 900), titles=None, img=None):
    symbols = [{"detail": d, "sheet": "S3002", "x": x, "y": Y + 20} for d, x in (a, b)]
    titles = titles or {(d, "S3002"): "BASEMENT WALL SECTION" for d in "45"}
    img = _walls() if img is None else img
    return sx.unclear([((100, Y), (1000, Y))], symbols, titles, PPF, lambda p, q: sx.drawn_solid(img, p, q, PPF))


def test_two_sections_of_one_name_far_apart_on_one_wall():
    ((a, b, feet),) = _cuts()
    assert (a["detail"], b["detail"], round(feet)) == ("5", "4", 78)


@pytest.mark.parametrize("kw", [
    {"b": ("4", 400)},                                                              # 22 ft apart
    {"b": ("5", 900)},                                                              # one section, cut twice
    {"titles": {("5", "S3002"): "BASEMENT WALL SECTION", ("4", "S3002"): "FOUNDATION WALL AT RAMP"}},
    {"img": _walls(gap=True)},                                                      # two walls in one line
    {"img": _walls(side=True)},                                                     # another wall ends between them
])
def test_a_wall_whose_sections_need_no_extent(kw):
    assert _cuts(**kw) == []


# --- roof deck with no roof plan ---------------------------------------------------

INDEX = "SHEET INDEX\n" + "\n".join(f"A{n} FLOOR PLAN" for n in range(101, 109))


def _roof(index=INDEX, plan="RD-1\nELEV 01", extra=""):
    pages = [_page(1, "G001", "general"), _page(2, "S1007", "structural"), _page(3, "S4020", "structural"), _page(4, "A101", "architectural")]
    said = [index, plan, "METAL DECK SCHEDULE\nRD-1/ELEVATOR\nROOF\n1 1/2\" 20 GA", extra]
    return run_all(pages, [_chunk(p, t) for p, t in zip(pages, said)], only={roof_plans.CHECK})[0]


def test_roof_deck_in_a_set_with_no_roof_plan():
    (f,) = _roof()
    assert f.facts == {"mark": "RD-1", "location": "ELEVATOR ROOF", "sheets": ["S1007"]}
    assert f.evidence[0]["sheetNumber"] == "S1007"


@pytest.mark.parametrize("kw", [
    {"index": INDEX + "\nA109 ROOF PLAN"},   # the index lists it: not uploaded, not missing
    {"extra": "ROOF FRAMING PLAN"},
    {"index": "GENERAL NOTES"},              # no index: nobody can say
    {"plan": "FD-1"},                        # scheduled, drawn nowhere
])
def test_a_roof_plan_that_exists_or_may_exist(kw):
    assert _roof(**kw) == []


def test_all_four_run_in_a_review_and_the_roof_plan_is_about_the_set():
    assert {parapets.CHECK, wo.CHECK, sx.CHECK} <= set(rfi_review.PDF_CODE_CHECKS)
    assert roof_plans.CHECK in rfi_review.TEXT_CODE_CHECKS and roof_plans.CHECK in rfi_review.SET_CODE_CHECKS
    assert {parapets.CHECK, wo.CHECK, sx.CHECK, roof_plans.CHECK} <= set(rfi_review.CODE_CHECK_WORDS)
