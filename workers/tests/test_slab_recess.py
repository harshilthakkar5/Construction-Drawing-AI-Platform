"""slab_recess: a recessed slab labelled on the first floor plan where the
foundation plan says nothing about the slab's level (built from Madison 9358,
A1.1B and S1.1B, which agree)."""

import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import slab_recess as sr  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

LABEL = "RECESSED SLAB AT WALK IN COOLER"


def _sheet(title, texts, shift=(0, 0)):
    dx, dy = shift
    page = fitz.open().new_page(width=1000, height=900)
    page.insert_text((400, 870), title, fontsize=8)
    page.insert_text((400, 885), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    for i, c in enumerate("1234"):
        page.draw_circle((200 + 200 * i + dx, 60 + dy), 14)
        page.insert_text((197 + 200 * i + dx, 64 + dy), c, fontsize=10)
    for j, r in enumerate("ABC"):
        page.draw_circle((60 + dx, 200 + 250 * j + dy), 14)
        page.insert_text((57 + dx, 204 + 250 * j + dy), r, fontsize=10)
    for (x, y), text in texts:
        page.insert_text((x + dx, y + dy), text, fontsize=7)
    return page


def _found(struct, arch=(((420, 300), LABEL),), title="FIRST FLOOR PLAN", note=""):
    typical = ((640, 640), "TOP OF SLAB = 100' - 0\"")
    sheets = {1: _sheet(title, arch), 2: _sheet("FOUNDATION PLAN", [typical, *struct], shift=(20, 10))}
    pages = [Page("a", "x", 1, 1, "A1.1", "A1.1", "architectural", sheet_kind="plan"),
             Page("s", "x", 2, 2, "S1.1", "S1.1", "structural", sheet_kind="plan")]
    chunks = [Chunk("c", "a", "\n".join(t for _, t in arch), None), Chunk("d", "s", "FOUNDATION PLAN\n" + note, None)]
    return sr.findings(pages[:1], chunks, lambda d, n: sheets[n], every=pages)


def test_a_recess_the_foundation_plan_does_not_mention_is_found():
    # a footing well below the slab and a wall top are not an answer
    (f,), notes = _found([((430, 320), "96' - 0\""), ((430, 340), "TW = 99' - 4\"")])
    assert notes == [] and LABEL in f.question and f.facts["grid"] == "2/A"
    box = f.evidence[1]["bbox"]
    assert box["x"] < 440 + 40 < box["x"] + box["width"] and box["y"] < 310 < box["y"] + box["height"]


def test_structure_has_answered():
    for text in ("T/SLAB= 99' - 4\"", "99' - 4\"", "8\"", "SLAB DROP"):
        assert _found([((450, 330), text)]) == ([], []), text
    assert _found([], note="SEE ARCH FOR DEPRESSED AREAS") == ([], [])
    # the architect sends the reader back to structural: that note settles nothing
    back = (((420, 300), "RECESSED SLAB, SEE STRUCTURAL"),)
    assert len(_found([], arch=back, note="SEE ARCH FOR DEPRESSED AREAS")[0]) == 1


def test_what_is_not_a_place_on_the_slab_on_grade_is_not_read():
    assert _found([], arch=(((420, 300), "34 RECESSED SLAB"),)) == ([], [])   # a keynote list
    assert _found([], arch=(((850, 300), LABEL),)) == ([], [])                # beside the plan
    assert _found([], title="SECOND FLOOR PLAN") == ([], [])
    assert _found([], note="BASEMENT WALL") == ([], [])


def test_heights_and_the_slab_level():
    assert sr.heights("( -0' - 8\" )") == [-8 / 12] and sr.heights("99' - 4\"") == [99 + 4 / 12]
    assert sr.slab_level(["TOP OF SLAB = 100' - 0\"", "T/SLAB = 100' - 0\"", "T/SLAB= 99' - 4\"", "96' - 0\""]) == 100
