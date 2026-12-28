"""A loaded column footing drawn with no pile on a plan that puts piles in the
others. Read off the drawing, no model.

Madison 8027, bidder question 6: S002 "FOUNDATION LOADS AND HELICAL PILE LAYOUT"
prints 30 / 15 / 10 KIPS for the column at 10/A and draws its footing with no
pile in it; every other loaded footing has one or more.

A footing is a dashed outline with four corners around a grid crossing, and the
piles are the sheet's one set of equal filled dots that lands in nearly all of
them. An empty footing counts only when a column load ("DL = 30 KIPS", not KLF)
is printed nearest to it: a stoop's outline is empty too, and carries none. A
plan printing no column loads is not read.
"""

from __future__ import annotations

import collections
import re

import fitz

CHECK = "footing_without_piles"
LOAD = re.compile(r"\b\d+(?:\.\d+)?\s*(?:KIPS?|K)\b", re.I)
_PILE = re.compile(r"\b(?:PILES?|PIERS?)\b", re.I)
MIN_FT, MAX_FT = 2.5, 14.0
MIN_FOOTINGS = 5
MIN_SHARE = 0.8           # nearly every loaded footing has its piles
MIN_DOTS, DOT_PT = 8, (3.0, 20.0)
LOAD_FT = 10.0            # a load is printed this close to its footing
MAX_PLAN_PPF = 18.0       # 1/4" = 1'-0"
PAD_FT = 2.0

Box = tuple[float, float, float, float]


def outlines(segs, crossings, ppf: float) -> list[Box]:
    """Footing-sized boxes whose four corners are drawn, around a grid crossing.
    `segs`: (x0, y0, x1, y1, …) display. Pure."""
    ends = collections.defaultdict(list)
    for x0, y0, x1, y1, *_ in segs:
        if abs(y0 - y1) < 0.2 and abs(x1 - x0) > 1:
            for x, other in ((x0, x1), (x1, x0)):
                ends[round(x), round(y0)].append((x, y0, 1 if other > x else -1))
    corners = collections.defaultdict(set)  # (which way it opens across, down) → points
    for x0, y0, x1, y1, *_ in segs:
        if abs(x0 - x1) < 0.2 and abs(y1 - y0) > 1:
            for y, other in ((y0, y1), (y1, y0)):
                for i in (-1, 0, 1):
                    for j in (-1, 0, 1):
                        for x, at, way in ends.get((round(x0) + i, round(y) + j), ()):
                            if abs(x - x0) < 0.6 and abs(at - y) < 0.6:
                                corners[way, 1 if other > y else -1].add((round(x0, 1), round(y, 1)))

    def there(way, x, y):
        return any(abs(a - x) < 0.8 and abs(b - y) < 0.8 for a, b in corners[way])

    return sorted({(x0, y0, x1, y1) for x0, y0 in corners[1, 1] for x1, y1 in corners[-1, -1]
                   if MIN_FT * ppf <= x1 - x0 <= MAX_FT * ppf and MIN_FT * ppf <= y1 - y0 <= MAX_FT * ppf
                   and any(x0 < a < x1 and y0 < b < y1 for a, b in crossings)
                   and there((-1, 1), x1, y0) and there((1, -1), x0, y1)})


def _gap(box: Box, point) -> float:
    dx, dy = max(box[0] - point[0], 0, point[0] - box[2]), max(box[1] - point[1], 0, point[1] - box[3])
    return (dx * dx + dy * dy) ** 0.5


def empty(boxes: list[Box], loads: list[tuple[float, float, str]], dots: list[list[tuple[float, float]]],
          ppf: float) -> list[tuple[Box, str]]:
    """(footing, its load) for the loaded footings with no pile, when nearly all
    the others have one. `dots`: one list of centres per dot size. Pure."""
    loaded: dict[Box, str] = {}
    for x, y, text in loads:
        near = min(boxes, key=lambda b: _gap(b, (x, y)), default=None)
        if near and _gap(near, (x, y)) <= LOAD_FT * ppf:
            loaded.setdefault(near, text)
    if len(loaded) < MIN_FOOTINGS:
        return []
    for centres in dots:
        without = [b for b in loaded if not any(_gap(b, c) == 0 for c in centres)]
        if len(loaded) - len(without) >= MIN_SHARE * len(loaded):
            return [(b, loaded[b]) for b in without]
    return []


def _dots(page) -> list[list[tuple[float, float]]]:
    sizes = collections.defaultdict(set)
    for path in page.get_cdrawings():
        fill = path.get("fill")
        if not fill or max(fill) > 0.3:
            continue
        r = fitz.Rect(path["rect"]) * page.rotation_matrix
        if abs(r.width - r.height) < 0.4 and DOT_PT[0] <= r.width <= DOT_PT[1]:
            sizes[round(r.width)].add((round((r.x0 + r.x1) / 2, 1), round((r.y0 + r.y1) / 2, 1)))
    return [sorted(v) for v in sizes.values() if len(v) >= MIN_DOTS]


def findings(pages, chunks, open_page) -> tuple[list, list[str]]:
    """footing_without_piles findings, one per footing."""
    import plan_match
    from pier_geometry import text_lines
    from rfi_checks import Finding, fingerprint, normalize, page_label
    from slab_openings import _evidence, _grid, _segs
    from tag_lengths import near_grid

    said = collections.defaultdict(str)
    for c in chunks:
        said[c.page_id] += "\n" + c.text
    out, notes = [], []
    for row in pages:
        if row.discipline != "structural" or not (LOAD.search(said[row.id]) and _PILE.search(said[row.id])):
            continue
        try:
            page = open_page(row.document_id, row.page_number)
            scales = [s for s in plan_match.page_scales(page) or [] if s <= MAX_PLAN_PPF] if page is not None else []
            if not scales:
                continue
            ppf, dots, (columns, rows) = min(scales), _dots(page), _grid(page)
            if not dots or not columns or not rows:
                continue
            loads = [((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, t) for t, r, _ in text_lines(page) if LOAD.search(t)]
            boxes = outlines(_segs(page), [(x, y) for x in columns.values() for y in rows.values()], ppf)
            found = empty(boxes, loads, dots, ppf)
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Piles on {page_label(row)}: could not read the drawing ({type(exc).__name__})")
            continue
        for box, load in found:
            at = near_grid(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), columns, rows)
            plan, load = page_label(row), " ".join(load.split())
            out.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, normalize(row.sheet_number or str(row.page_number)), at),
                confidence="medium",
                subject=f"No piles shown at the {at} column footing on {plan}"[:120],
                question=(f"{plan} prints a column load ({load}) at the footing near grid {at} but draws no pile in it, "
                          f"while the other loaded column footings have piles. How many piles are required at {at}, "
                          f"and where do they go?"),
                evidence=[_evidence(row, page, box, ppf, f"footing at {at}, {load}, no pile drawn", "finding")],
                facts={"plan": plan, "grid": at, "load": load},
            ))
    return out, notes
