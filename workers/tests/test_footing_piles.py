"""footing_piles: a loaded column footing with no pile in it, on a plan that puts
piles in the others (Madison 8027 S002, the footing at 10/A)."""

import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import footing_piles as fp  # noqa: E402
from rfi_checks import Chunk, Page  # noqa: E402

HALF = 27  # a 6 ft footing at 1/8" = 1'-0"
AT = {f"{c}/{r}": (200 + 220 * i, 200 + 220 * j) for i, c in enumerate("123") for j, r in enumerate("ABC")}


def _found(no_piles=(), no_load=(), loads=True):
    doc = fitz.open()
    page = doc.new_page(width=1000, height=900)
    page.insert_text((500, 880), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    for i, c in enumerate("123"):
        page.draw_circle((200 + 220 * i, 60), 14)
        page.insert_text((197 + 220 * i, 64), c, fontsize=10)
    for j, r in enumerate("ABC"):
        page.draw_circle((60, 200 + 220 * j), 14)
        page.insert_text((57, 204 + 220 * j), r, fontsize=10)
    for name, (x, y) in AT.items():
        for a, b in (((-1, -1), (1, -1)), ((1, -1), (1, 1)), ((1, 1), (-1, 1)), ((-1, 1), (-1, -1))):  # dashes, corners drawn
            p, q = (fitz.Point(x + HALF * u, y + HALF * v) for u, v in (a, b))
            for s in range(0, 9, 2):
                page.draw_line(p + (q - p) * (s / 9), p + (q - p) * ((s + 1) / 9), width=0.4)
        if name not in no_piles:
            for dx, dy in ((0, -12), (-12, 10), (12, 10)):
                page.draw_circle((x + dx, y + dy), 3, color=(0, 0, 0), fill=(0, 0, 0))
        if loads and name not in no_load:
            page.insert_text((x + 34, y + 40), "DL = 30 KIPS", fontsize=8)
    rows = [Page("p", "d", 1, 1, "S002", "FOUNDATION LOAD PLAN", "structural", sheet_kind="plan")]
    text = "HELICAL PILE LAYOUT" + ("\nDL = 30 KIPS" if loads else "")
    return fp.findings(rows, [Chunk("c", "p", text, None)], lambda d, n: page)


def test_a_loaded_footing_with_no_pile_is_found():
    (f,), notes = _found(no_piles=["2/A"])
    assert notes == [] and f.facts["grid"] == "2/A" and "DL = 30 KIPS" in f.question
    box = f.evidence[0]["bbox"]
    assert box["x"] < 420 < box["x"] + box["width"] and box["y"] < 200 < box["y"] + box["height"]


def test_nothing_is_said_when_it_cannot_be_known():
    assert _found() == ([], [])                                     # every footing has its piles
    assert _found(no_piles=["2/A"], no_load=["2/A"]) == ([], [])    # a stoop: empty, and carries no load
    assert _found(no_piles=["1/A", "2/A", "3/A"]) == ([], [])       # piles are not in nearly all of them
    assert _found(no_piles=["2/A"], loads=False) == ([], [])
