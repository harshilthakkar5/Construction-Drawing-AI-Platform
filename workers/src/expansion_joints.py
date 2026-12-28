"""Check: a building expansion joint in the walls that no drawing carries into the floor — no model.

Madison 7528 A-551 details the joint at grid 17 in the roof and in the walls. No sheet
draws it in the slab or the footings, and no structural sheet mentions an expansion joint.
A bidder asked which floor detail applies; Addendum 3 pointed to the structural
drawings of Addendum 2.

Raised only when an architectural detail's TITLE names a wall joint at a grid line, and
neither a structural sheet nor a floor or slab joint title mentions one (an abbreviation
list is not a mention). A roof joint alone is not enough: a step in the roof has one
where the floor below has none. Pure: pages and chunks in, findings out.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint, page_label

CHECK = "expansion_joint_no_floor"

_JOINT = r"(?:EXPANSION|EXP\.?|SEISMIC|MOVEMENT)\s+(?:JOINTS?|JTS?\b\.?)"
_WALL_TITLE = re.compile(rf"\bWALL\s+{_JOINT}[^\n]{{0,30}}(?:@|\bAT\b)\s*(?:GRID|COL(?:UMN|\.)?|LINE)(?:\s+LINE)?\s+([A-Z]{{0,2}}\d{{0,2}}(?:\.\d+)?)\b")
_ABBREVIATION = re.compile(r"\bE\.?\s?J\.?\s*[=:-]?\s*$")
_FLOOR = re.compile(rf"\b(?:FLOOR|SLAB|FOUNDATION|FOOTING)\s+{_JOINT}|{_JOINT}[^\n]{{0,30}}\b(?:FLOOR|SLAB|FOUNDATION|FOOTING)\b")


def joints_with_no_floor(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    structural = False
    walls: dict[str, tuple] = {}
    for c in chunks:
        page = by_page.get(c.page_id)
        if page is None:
            continue
        upper = _upper(c.text)
        if _FLOOR.search(upper):
            return [], []
        if page.discipline == "structural":
            structural = True
            if any(not _ABBREVIATION.search(upper[: m.start()]) for m in re.finditer(_JOINT, upper)):
                return [], []
        elif page.discipline == "architectural" and page.sheet_number and not c.ocr:
            for m in _WALL_TITLE.finditer(upper):
                if m[1]:
                    walls.setdefault(m[1], (page, c, m))
    if not structural:
        return [], []
    findings = [
        Finding(
            check_type=CHECK, fingerprint=fingerprint(CHECK, grid), confidence="medium",
            subject=f"Expansion joint at grid {grid} not shown in the floor ({page_label(page)})",
            question=(f"{page_label(page)} details the building expansion joint at grid {grid} (\"{_quote(c.text, m.start(), m.end())}\"), "
                      "but no detail shows the joint in the concrete floor and no structural sheet mentions an expansion joint. "
                      f"Please show where the expansion joint crosses the slab and foundations at grid {grid}, and give the "
                      "floor joint detail."),
            evidence=[_evidence(page, c, _quote(c.text, m.start(), m.end()), term=c.text[m.start():m.end()])],
            facts={"grid": grid, "sheet": page.sheet_number})
        for grid, (page, c, m) in sorted(walls.items())]
    notes: list[str] = []
    return _cap(CHECK, findings, notes), notes
