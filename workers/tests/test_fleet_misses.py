"""The Madison 7528 bidder questions the first scan missed: a pit whose design is both delegated and
drawn (Add. 3 Q38) with nothing under its slab (Q34), an expansion joint that stops at the
floor (Q44), and an empty wall tag (Q8)."""

import sys
from pathlib import Path

import fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import empty_tags  # noqa: E402
import expansion_joints  # noqa: E402
import pits  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

NOTE = "3. DESIGN OF CONCRETE FIRE TEST PIT STRUCTURE DELEGATED TO CONTRACTOR ADHERING TO THESE GENERAL DIMENSIONS."
SLAB = '12" THICK TOP, #6@12" EACH\nWAY TOP AND BOTTOM'


def page(i, sheet, discipline, kind=None):
    return Page(id=f"p{i}", document_id="d", page_number=i, combined_page_number=i, sheet_number=sheet,
                discipline=discipline, sheet_kind=kind)


def chunk(i, p, text, y=100.0, ocr=False):
    return Chunk(id=f"c{i}", page_id=f"p{p}", text=text, bbox={"x": 100, "y": y, "width": 200, "height": 20}, ocr=ocr)


SITE, STRUCT, ARCH = page(1, "AS-003", "architectural"), page(2, "S-101", "structural"), page(3, "A-551", "architectural")


def pit(*texts, structural="FLOOR SLAB"):
    chunks = [chunk(i, 1, t, 100 + 60 * i) for i, t in enumerate(texts)] + [chunk(99, 2, structural)]
    return pits.delegated_and_drawn([SITE, STRUCT], chunks)[0], pits.pits_with_no_base([SITE, STRUCT], chunks)[0]


def test_a_pit_delegated_and_drawn_with_nothing_under_it():
    (design,), (base,) = pit("A1\nFIRE TEST PIT\n1/4\" = 1'-0\"", NOTE, SLAB)
    assert "design" in design.question and '#6@12"' in design.question and design.evidence[0]["sheetNumber"] == "AS-003"
    assert "fire test pit" in base.subject and "base course" in base.question


def test_a_delegated_design_the_sheet_does_not_draw_is_no_conflict():
    assert pit("FIRE TEST PIT", NOTE)[0] == []
    # Another detail's bars, far across the sheet (navy-pier AS501).
    chunks = [chunk(1, 1, NOTE, 100), chunk(2, 1, SLAB, 900)]
    assert pits.delegated_and_drawn([SITE], chunks)[0] == []


@pytest.mark.parametrize("note", ["DESIGN OF PRECAST CONCRETE STAIRS DELEGATED TO CONTRACTOR",
                                  "DESIGN OF ALL COLD FORMED METAL FRAMING DELEGATED TO CONTRACTOR",
                                  "CONNECTION DESIGN BY PRECAST CONTRACTOR"])
def test_a_suppliers_design_is_left_alone(note):
    assert pit(note, SLAB)[0] == []


def test_a_base_said_anywhere_on_the_sheet_or_a_structural_pit_answers():
    assert pit("FIRE TEST PIT", SLAB, '6" BASE COURSE')[1] == []
    assert pit("FIRE TEST PIT", SLAB, structural="FIRE TEST PIT, SEE 4/S-501")[1] == []
    assert pit("TREE PLANTING PIT DETAIL", SLAB)[1] == []


TITLE = "3\" = 1'-0\"\nE7\nWALL EXP. JOINT PLAN DETAIL @ GRID 17"


def joints(arch, structural="FLOOR SLAB"):
    return expansion_joints.joints_with_no_floor([ARCH, STRUCT], [chunk(1, 3, arch), chunk(2, 2, structural)])[0]


def test_a_wall_joint_no_drawing_carries_into_the_floor():
    (f,) = joints(TITLE)
    assert f.facts["grid"] == "17" and "expansion joint" in f.question and f.confidence == "medium"
    assert len(joints(TITLE, "EJ EXPANSION JOINT")) == 1  # an abbreviation list shows nothing


@pytest.mark.parametrize("arch, structural", [
    (TITLE, '2" EXPANSION JOINT, SEE ARCH'),
    (TITLE + "\nFLOOR EXPANSION JOINT DETAIL", "FLOOR SLAB"),
    ("ROOF EXP. JOINT SECTION DETAIL @ GRID 29", "FLOOR SLAB"),
    ("WALL EXPANSION JOINT DETAIL", "FLOOR SLAB"),
])
def test_a_joint_shown_or_not_a_building_joint_is_silent(arch, structural):
    assert joints(arch, structural) == []


def tagged_plan(rotation=0, *, blank="outlined", label="", empties=1):
    """Ten wall tags on a plan and `empties` more with nothing in them."""
    doc = fitz.open()
    p = doc.new_page(width=800, height=600)
    boxes = [fitz.Rect(60 + 60 * i, 100, 78 + 60 * i, 118) for i in range(10 + empties)]
    p.draw_line((0, 109), (800, 109))
    for i, r in enumerate(boxes):
        shape = p.new_shape()
        shape.draw_rect(r)
        shape.finish(color=None, fill=(1, 1, 1))
        if i < 10 or blank == "outlined":
            c = [r.tl, r.tr, r.br, r.bl]
            for a, b in zip(c, c[1:] + c[:1]):
                shape.draw_line(a, b)
                shape.finish(color=(0, 0, 0), width=0.4)
        shape.commit()
        text = "A005" if i < 10 else label
        if text:
            p.insert_text((r.x0 + 1, r.y1 - 6), text, fontsize=6)
    p.insert_text((boxes[-1].x0, 140), "1003", fontsize=8)
    p.set_rotation(rotation)
    return fitz.open("pdf", doc.tobytes())


def empty(doc, text="PARTITION TYPE A005"):
    rows = [page(1, "A-104", "architectural", "plan")]
    return empty_tags.findings(rows, [chunk(1, 1, text)], lambda d, n: doc[0])[0]


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_an_empty_wall_tag_is_raised_where_it_is_drawn(rotation):
    doc = tagged_plan(rotation)
    (f,) = empty(doc)
    assert f.subject == "Empty wall tag on A-104 near 1003" and "A005" in f.question
    b = f.evidence[0]["bbox"]
    assert (round(b["x"]), round(b["y"])) == (660, 100)  # unrotated, as every stored box
    assert empty(doc, "DOOR SCHEDULE")[0].subject.startswith("Empty tag on")


def test_what_is_not_an_empty_tag():
    assert empty(tagged_plan(blank="mask only")) == []  # a white square hiding lines
    assert empty(tagged_plan(label="?")) == []
    assert empty(tagged_plan(empties=3)) == []  # too many to be a slip
