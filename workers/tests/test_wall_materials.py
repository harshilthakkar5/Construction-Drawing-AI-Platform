"""wall_materials: a CMU-wall section and a concrete-wall section cut through
walls a foundation plan draws alike (Warner Park 9502 bidder Q26/Q27: S200
cuts 7/S800 TYP REINF'D CMU WALL through walls drawn like the one 1/S800
CONCRETE FROST WALL cuts)."""

import sys
from pathlib import Path

import fitz
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import detail_map  # noqa: E402
import section_cuts  # noqa: E402
import wall_materials  # noqa: E402
from rfi_checks import Page  # noqa: E402

PPF = 9.0  # 1/8" = 1'-0"
TITLES = {("S800", "1"): "CONCRETE FROST WALL", ("S800", "7"): "TYP REINF'D CMU WALL"}


def test_a_title_names_one_wall_material_or_none():
    assert wall_materials.material("CONCRETE FROST WALL") == "concrete"
    assert wall_materials.material("TYP REINF'D CMU WALL") == "CMU"
    assert wall_materials.material("MASONRY WALL AT DOCK") == "CMU"
    assert wall_materials.material("CONCRETE WALL JOINTS") is None  # about the joints
    assert wall_materials.material("TYPICAL CMU WALL REINFORCEMENT AT OPENINGS") is None
    assert wall_materials.material("CMU WALL ON CONCRETE FOOTING WALL") is None  # names both
    assert wall_materials.material("TYPICAL STOOP") is None


def test_thickness_is_measured_between_line_centres():
    img = np.full((200, 400), 255, np.uint8)
    img[80:82, :] = 0  # a thin line
    img[104:110, :] = 0  # a heavy one: centre at 106.5, 26px from the thin one's 80.5
    run = ((0.0, 46.75), (200.0, 46.75))  # centre line between them, in points (ZOOM 2)
    assert abs(wall_materials.drawn_inches(img, run, PPF) - 26 / 2 / PPF * 12) < 0.01


def test_one_concrete_cut_matches_the_cmu_cuts_drawn_alike():
    cuts = [{"ref": "1/S800", "material": "concrete", "inches": 16.0},
            {"ref": "7/S800", "material": "CMU", "inches": 16.5},
            {"ref": "7/S800", "material": "CMU", "inches": 12.0}]
    (k, alike), = wall_materials.conflicts(cuts)
    assert k["ref"] == "1/S800" and [c["inches"] for c in alike] == [16.5]
    assert wall_materials.conflicts(cuts[:1] + cuts[2:]) == []


def _plan(*, cmu_gap=12, hatch=False):
    """Two foundation walls, one cut by 1/S800 (concrete), one by 7/S800 (CMU)."""
    doc = fitz.open()
    page = doc.new_page(width=1600, height=1100)
    page.insert_text((700, 1050), "FOUNDATION PLAN", fontsize=24)
    page.insert_text((700, 1070), "SCALE: 1/8\" = 1'-0\"", fontsize=8)
    for y, gap, detail in ((300, 12, "1"), (600, cmu_gap, "7")):
        page.draw_line((200, y), (560, y), width=1)
        page.draw_line((200, y + gap), (560, y + gap), width=1)
        page.insert_text((376, y - 30), detail, fontsize=8)
        page.insert_text((370, y - 20), "S800", fontsize=8)
    if hatch:
        for x in range(210, 560, 8):
            page.draw_line((x, 600), (x + 8, 612), width=0.5)
    return doc


def _found(doc, monkeypatch):
    entry = detail_map.read_page(doc[0])

    def ensure(rows, open_page, *a, **k):
        return {(r.document_id, r.page_number): entry if r.sheet_number == "S200"
                else {"details": {"1": TITLES[("S800", "1")], "7": TITLES[("S800", "7")]}, "links": []} for r in rows}

    monkeypatch.setattr(detail_map, "ensure", ensure)
    pages = [Page("p1", "d1", 1, 1, "S200", sheet_kind="plan"), Page("p2", "d1", 2, 2, "S800", sheet_kind="detail")]
    return wall_materials.findings(pages, [], lambda doc_id, n: doc[0] if n == 1 else None)


def test_a_cmu_section_cut_through_a_wall_drawn_like_the_concrete_one_is_found(monkeypatch):
    found, notes = _found(_plan(), monkeypatch)
    assert notes == [] and len(found) == 1
    f = found[0]
    assert f.check_type == "wall_material_conflict" and f.confidence == "low"
    assert f.facts == {"sheet": "S200", "cmu": ["7/S800"], "concrete": "1/S800", "inches": 16}
    box = f.evidence[0]["bbox"]  # the CMU cut's wall, not just its symbol
    assert box["x"] < 200 and box["x"] + box["width"] > 560 and box["y"] < 606 < box["y"] + box["height"]
    assert "7/S800" in f.question and "1/S800" in f.question and "CMU or concrete" in f.question


def test_walls_drawn_differently_say_nothing(monkeypatch):
    assert _found(_plan(cmu_gap=6), monkeypatch)[0] == []  # the CMU wall is drawn thinner
    assert _found(_plan(hatch=True), monkeypatch)[0] == []  # the CMU wall is hatched
    assert section_cuts.ZOOM == 2.0  # the measure above assumes it
