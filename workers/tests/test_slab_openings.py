"""slab_openings: an opening the architect dimensions that the structural plan of
the floor leaves out or draws another size (9361 garage: the shaft beside stair 05
on A1012-B .. A1016-B, absent from S1002-B .. S1006-B)."""

import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import slab_openings as so  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

PPF = 9.0  # 1/8" = 1'-0"


def _sheet(boxes, dx=0.0, colour=(0, 0, 0), labels=()):
    """A plan with a 3 x 3 grid and crossed openings (x, y, w ft, h ft)."""
    doc = fitz.open()
    page = doc.new_page(width=1600, height=1100)
    page.insert_text((700, 1070), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    for label, x, y in [(n, 200 + 300 * i + dx, 80) for i, n in enumerate("123")] + \
                       [(n, 80 + dx, 200 + 300 * i) for i, n in enumerate("ABC")]:
        page.draw_circle((x, y), 14, color=(0, 0, 0))
        page.insert_text((x - 3, y + 4), label, fontsize=10)
    for x, y, w, h in boxes:
        r = fitz.Rect(x + dx, y, x + dx + w * PPF, y + h * PPF)
        page.draw_rect(r, color=colour)
        page.draw_line(r.tl, r.br, color=colour)
        page.draw_line(r.tr, r.bl, color=colour)
    for x, y, text in labels:
        page.insert_text((x + dx - 15, y), text, fontsize=8)
        page.insert_text((x + dx - 12, y + 12), "OPNG", fontsize=8)
    return doc


STAIR, SHAFT = (300, 300, 10, 15), (640, 560, 4, 3)
ARCH = [STAIR, SHAFT]
LABEL = [(658, 610, "4'-0\"")]


def _found(arch, struct, floors=("2ND FLR SLAB EDGE PLAN", "P2 FLR FRAMING PLAN"), extra=()):
    docs = [arch, struct]
    rows = [Page("a", "d0", 1, 1, "A102", floors[0], "architectural", sheet_kind="plan"),
            Page("s", "d1", 1, 2, "S102", floors[1], "structural", sheet_kind="plan")]
    rows += [Page(f"x{i}", "d9", 1, 9, f"S20{i}", t, "structural", sheet_kind="section") for i, t in enumerate(extra)]
    chunks = [Chunk("c", "a", "4'-0\"\nOPNG", None)]
    return so.findings(rows, chunks, lambda d, n: docs[int(d[1:])][0])[0]


def test_an_opening_the_structural_plan_leaves_out_is_found():
    f, = _found(_sheet(ARCH, labels=LABEL), _sheet([STAIR], dx=40))
    assert f.facts["kind"] == "missing" and f.facts["opening"] == "4'-0\" x 3'-0\"" and f.facts["grid"] == "3/B"
    assert "A102 dimensions" in f.question and "S102 draws no opening" in f.question
    box = f.evidence[0]["bbox"]  # on the structural sheet, whose grid sits 40pt further right
    assert f.evidence[0]["sheetNumber"] == "S102" and box["x"] < 680 < 716 < box["x"] + box["width"]


def test_an_opening_drawn_another_size_is_found():
    f, = _found(_sheet(ARCH, labels=LABEL), _sheet([STAIR, (640, 560, 5, 3)]))
    assert f.facts["kind"] == "size" and "about 5'-0\" x 3'-0\"" in f.question


def test_nothing_is_said_when_it_cannot_be_known():
    arch = _sheet(ARCH, labels=LABEL)
    assert _found(arch, _sheet(ARCH)) == []                       # both draw it
    assert _found(_sheet(ARCH), _sheet([STAIR])) == []            # no opening length printed: may be a shaft's floor
    assert _found(arch, _sheet([])) == []                         # structure crosses no opening here at all
    assert _found(arch, _sheet([STAIR]), ("2ND FLR PLAN", "3RD FLR PLAN")) == []


def test_a_parking_level_is_the_numbered_floor_only_without_one_of_that_number():
    assert so.floor_of("P2 FLR FRAMING PLAN") == "LEVEL P2" and so.floor_of("7TH FLR PLAN") == "LEVEL 7"
    assert so.same_floor("LEVEL P2", "LEVEL 2", {"LEVEL P2", "LEVEL 1"})
    assert not so.same_floor("LEVEL P2", "LEVEL 2", {"LEVEL P2", "LEVEL 2"})
    assert not so.same_floor("LEVEL P2", "LEVEL 3", {"LEVEL P2"})


def test_pale_background_lines_are_marked():
    segs = so._segs(_sheet([STAIR], colour=(0.75, 0.75, 0.75))[0])
    assert any(s[4] for s in segs) and not any(s[4] for s in so._segs(_sheet([STAIR])[0]))
