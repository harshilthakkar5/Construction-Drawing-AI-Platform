"""wall_thickness: a plan that dimensions its walls' thickness across them answers a
sheet-wide "no wall thickness is given" claim (9502 S200: 1'-4" at W28, 1'-8" at W90,
which a paid review read past and kept "S200 prints no wall thickness")."""

import sys
from pathlib import Path

import fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import rfi_review  # noqa: E402
import wall_thickness  # noqa: E402


def _plan(dimensions: int, rotate: int = 0, text: str = "1'-4\""):
    """Four 16" walls at 1/8" = 1'-0" (12pt apart), `dimensions` of them with `text` beside."""
    doc = fitz.open()
    page = doc.new_page(width=1600, height=1100)
    page.insert_text((700, 1070), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    for k, y in enumerate((200, 400, 600, 800)):
        page.draw_line((200, y), (560, y), width=1)
        page.draw_line((200, y + 12), (560, y + 12), width=1)
        if k < dimensions:
            page.insert_text((300, y - 4), text, fontsize=7)
    page.set_rotation(rotate)
    return doc


@pytest.mark.parametrize("rotate", [0, 90])
def test_a_plan_that_dimensions_its_walls_is_read_so(rotate):
    doc = _plan(4, rotate)
    measured, hits = wall_thickness.read(doc[0])
    assert measured == 4 and hits == 4
    assert wall_thickness.dimensions_walls(measured, hits)


def test_no_dimension_or_a_lone_one_or_one_of_another_width_says_nothing():
    assert wall_thickness.read(_plan(0, 0)[0])[1] == 0
    assert not wall_thickness.dimensions_walls(*wall_thickness.read(_plan(1, 0)[0]))  # one 16" string: a coincidence
    assert wall_thickness.read(_plan(4, 0, "8\"")[0])[1] == 0  # 8" beside a 16" wall is something else


def test_the_share_and_the_count_both_matter():
    assert wall_thickness.dimensions_walls(23, 10)  # 9502 S200
    assert not wall_thickness.dimensions_walls(47, 9)  # 9358 S1.1A, the highest share of any other plan
    assert not wall_thickness.dimensions_walls(70, 2)
    assert not wall_thickness.dimensions_walls(5, 2)
    assert not wall_thickness.dimensions_walls(20, 4)


S200_CLAIM = {
    "kind": "missing", "checkId": "CE-04-08-Q01",
    "element": "Concrete frost wall / foundation wall thickness",
    "issue": "Detail 1/S800 gives frost wall thickness as 'SEE PLAN'. S200 labels walls only by footing marks "
             "W24/W28/W30/W90 and prints no wall thickness.",
    "location": "detail 1/S800, S200 foundation plan, S002 wall footing schedule",
}


def test_a_sheet_wide_thickness_claim_is_answered_by_a_plan_that_dimensions_walls():
    why = rfi_review.wall_thickness_on_plan(S200_CLAIM, ["S200"])
    assert why and "S200" in why
    assert rfi_review.wall_thickness_on_plan(S200_CLAIM, []) is None


@pytest.mark.parametrize("change", [
    {"location": "along EK, S200"},  # one wall: it may be the one left undimensioned
    {"location": "grid 1 between EH and EK"},
    {"issue": "The wall at 3/B is not dimensioned for thickness."},
    {"kind": "conflict"},
    {"element": "Frost wall top elevation", "issue": "T/WALL is SEE PLAN and S200 prints no TW at the ledge."},
    # 9782 Parks: names a thickness it was given, and asks about something else
    {"element": "CMU walls MW1/MW2/MW3", "issue": "The CMU wall schedule gives thickness (8\" or 4\") but no fire "
                                                   "rating. Wall ratings are not readable on A101."},
])
def test_a_claim_about_one_wall_or_another_value_stands(change):
    assert rfi_review.wall_thickness_on_plan({**S200_CLAIM, **change}, ["S200"]) is None
