"""A wall drawn one thickness on the plan and dimensioned another in the section
cut through it. Read off both drawings, no model.

Warner Park (Madison 9502) bidder Q32: 2/S800 "TYPICAL STOOP" dimensions the
stoop wall 8", and S200 draws the two stoop walls it is cut through 12" thick.

The section's side is a printed length of a wall's size, on a level dimension
line between two ticks, drawn to the detail's own printed scale, whose two ends
run on as the wall's faces. The plan's side is measured along the symbol's own
cut line: every unbroken line it crosses squarely, at the plan's printed scale.
Neighbouring lines (a ledge, a brick face) may add up to the wall, so the plan
agrees when ANY run of them makes one of the section's thicknesses. A symbol
marked SIM is of a similar wall, not this one, and is skipped.
"""

from __future__ import annotations

import collections
import math
import re

import fitz

import section_cuts as sc

CHECK = "wall_thickness_conflict"
MIN_IN, MAX_IN = 4.0, 26.0
ON_SCALE_IN = 1.0         # the printed length is drawn true: it was read right
DIFF_IN = 3.0             # what a person would scale off as another thickness
FACE_THICKNESSES = 1.5    # a wall's face runs on at least this many thicknesses
MIN_DETAIL_PPF = 18.0     # 1/4" = 1'-0": a plan at or under it, a section over it
TICK_PT = (2.0, 14.0)
LINE_PT = 20.0            # a plan line this long at the cut is a wall face; a footing's dashes are shorter
SYMBOL_PT = 34.0          # a cut line starts this close to its symbol
PAD_FT = 3.0
_NTS = re.compile(r"\d['\"”’].*\bN\.?T\.?S\b", re.I)
_NOTE = re.compile(r"\s+(TYP|UNO|U\.N\.O)\.?$", re.I)


def dimensioned(texts, segs, ppf: float) -> list[tuple[float, float, float, float]]:
    """(inches, y, left x, right x) for the level printed lengths of a wall's size
    whose own dimension line and ticks measure them true. `texts`: (text, rect,
    'h'|'v'); `segs`: (x0, y0, x1, y1, …). Pure."""
    from rfi_review import parse_length

    ticks = collections.defaultdict(list)
    for x0, y0, x1, y1, *_ in segs:
        if TICK_PT[0] <= math.hypot(x1 - x0, y1 - y0) <= TICK_PT[1] and 0.6 <= abs(x1 - x0) / max(1e-6, abs(y1 - y0)) <= 1.7:
            for x, y in ((x0, y0), (x1, y1), ((x0 + x1) / 2, (y0 + y1) / 2)):  # a tick may be drawn as two halves
                ticks[round(y)].append((x, y))
    spans = set()
    for x0, y0, x1, y1, *_ in segs:
        if abs(y1 - y0) >= 0.3 or abs(x1 - x0) <= 4:
            continue
        lo, hi = min(x0, x1) - 1, max(x0, x1) + 1
        at = sorted({round(x, 1) for k in (-1, 0, 1) for x, y in ticks.get(round(y0) + k, ()) if abs(y - y0) <= 0.6 and lo <= x <= hi})
        at = [x for i, x in enumerate(at) if i == 0 or x - at[i - 1] > 1]
        spans |= {(round(y0, 1), a, b) for a, b in zip(at, at[1:])}
    # "20'-6\" NTS" beside it: a section broken along its length, whose 1'-0" is a
    # drain in the floor (7528 8/S-503), not a wall cut across.
    broken = [(r[1] + r[3]) / 2 for text, r, way in texts if way == "h" and _NTS.search(text)]
    out = []
    for text, r, way in texts:
        inches = parse_length(_NOTE.sub("", text)) if way == "h" else None
        if not inches or not MIN_IN <= inches <= MAX_IN:
            continue
        x, y, h = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2, r[3] - r[1]
        if any(abs(v - y) <= h / 2 for v in broken):
            continue
        near = [(abs(s[0] - y), s) for s in spans
                if -0.6 * h <= s[0] - y <= 1.3 * h and abs((s[1] + s[2]) / 2 - x) <= max(3, 0.15 * (s[2] - s[1]))]
        if near:
            line, a, b = min(near)[1]
            if abs((b - a) / ppf * 12 - inches) <= ON_SCALE_IN:
                out.append((inches, line, a, b))
    return out


def _run(dark, x: float, y: float, ux: float, uy: float, limit: float) -> float:
    """How far the ink runs on both ways from a point along a direction, in points."""
    total = 0.0
    for way in (-1, 1):
        i = miss = 0
        while i / sc.ZOOM < limit and miss < 2:
            i += 1
            if any(dark(x + way * ux * i / sc.ZOOM - uy * o, y + way * uy * i / sc.ZOOM + ux * o) for o in (-0.5, 0, 0.5)):
                total, miss = total + 1 / sc.ZOOM, 0
            else:
                miss += 1
    return total


def _dark(img):
    h, w = img.shape
    return lambda x, y: 0 <= int(y * sc.ZOOM) < h and 0 <= int(x * sc.ZOOM) < w and img[int(y * sc.ZOOM), int(x * sc.ZOOM)] < 128


def crossed(dark, start, end) -> list[float]:
    """Distances from `start` at which the line start→end squarely crosses an
    unbroken line. Pure over `dark`."""
    d = math.dist(start, end)
    ux, uy = (end[0] - start[0]) / d, (end[1] - start[1]) / d
    out, first = [], None
    for i in range(int(d * 4) + 1):
        x, y = start[0] + ux * i / 4, start[1] + uy * i / 4
        on = all(dark(x - uy * o, y + ux * o) for o in (-3, 3)) and _run(dark, x, y, -uy, ux, LINE_PT) >= LINE_PT
        if on and first is None:
            first = i
        elif not on and first is not None:
            out.append((first + i - 1) / 8)
            first = None
    return out


def walls(at: list[float], ppf: float) -> list[list[float]]:
    """The crossed lines as walls: per group of lines a wall's thickness or less
    apart, every thickness its lines could make (inches), the whole one first. Pure."""
    groups, out = [], []
    for v in at:
        if groups and (v - groups[-1][-1]) / ppf * 12 <= MAX_IN:
            groups[-1].append(v)
        else:
            groups.append([v])
    for g in groups:
        sizes = [(b - a) / ppf * 12 for i, a in enumerate(g) for b in g[i + 1:]]
        sizes = sorted((s for s in sizes if s <= MAX_IN), reverse=True)
        if sizes and sizes[0] >= MIN_IN:
            out.append(sizes)
    return out


def cut_line(symbol: tuple[float, float], segs) -> tuple | None:
    """(near end, far end) of the line leaving a section symbol. Pure."""
    best = None
    for x0, y0, x1, y1, *_ in segs:
        d = math.hypot(x1 - x0, y1 - y0)
        if d < 20:
            continue
        for a, b in (((x0, y0), (x1, y1)), ((x1, y1), (x0, y0))):
            if math.dist(a, symbol) <= SYMBOL_PT and math.dist(b, symbol) > math.dist(a, symbol) + 15 and (best is None or d > best[0]):
                best = (d, a, b)
    return best[1:] if best else None


def owner(x: float, y: float, titles):
    """The detail a dimension at (x, y) belongs to: the title in the first row under it that
    starts left of it. None when another title stands nearer to it sideways: a drawing may run
    out to the left of its title (Building 615 S-304), and then nothing says whose it is. Pure."""
    under = [t for t in titles if t[2].y1 > y]
    row = [t for t in under if t[2].y1 - min(u[2].y1 for u in under) < 60 and t[2].x0 - 60 <= x]
    if not row:
        return None
    best = max(row, key=lambda t: t[2].x0)
    away = lambda t: max(t[2].x0 - x, 0, x - t[2].x1)
    free = [t for t in under if not any(u[2].y1 < t[2].y0 - 60 and u[2].x0 < t[2].x1 and t[2].x0 < u[2].x1 for u in under)]
    return best if away(best) <= min(map(away, free), default=0) + 1 else None


def _sections(page) -> dict[str, dict]:
    """{detail number: {title, inches: [...], rect}} of the sheet's wall sections (display space)."""
    import plan_match
    import review_aids
    from slab_openings import _segs

    scales = [s for s in plan_match.page_scales(page) if s >= MIN_DETAIL_PPF]
    if not scales:
        return {}
    lines = review_aids._display_lines(page)
    titles = review_aids.detail_titles(lines)
    segs = _segs(page) if titles else []
    texts = [(t, r, "v" if vertical else "h") for t, r, vertical in lines]
    spans = [s for ppf in scales for s in dimensioned(texts, segs, ppf)]
    if not spans:
        return {}
    dark = _dark(sc.render(page))
    out: dict[str, dict] = {}
    for inches, y, a, b in spans:
        need = FACE_THICKNESSES * (b - a)
        if any(_run(dark, x, y, 0, 1, need) < need for x in (a, b)):
            continue
        mine = owner((a + b) / 2, y, titles)
        if mine and mine[0]:
            number, title, _ = mine
            d = out.setdefault(number, {"title": title, "inches": [], "rect": [a, y - need, b, y + need]})
            d["inches"].append(inches)
    return out


def _size(inches: float) -> str:
    from pier_geometry import fmt_inches

    return fmt_inches(inches) if inches >= 12 else f"{inches:g}\""


def _read_sections(page) -> dict:
    import page_memo

    return page_memo.memo("section_thickness@3", page, lambda: _sections(page))


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """wall_thickness_conflict findings, one per plan and section. `every` is where
    the section's sheet is looked up."""
    import callouts
    import plan_match
    from rfi_checks import Finding, fingerprint, normalize, page_label
    from slab_openings import _evidence, _segs

    sheets = {normalize(p.sheet_number): p for p in every or pages if p.sheet_number and p.discipline == "structural"}
    notes: list[str] = []
    found: dict[tuple, dict] = {}
    for row in pages:
        if row.discipline != "structural" or row.sheet_kind not in (None, "plan", "enlarged_plan", "other"):
            continue
        try:
            page = open_page(row.document_id, row.page_number)
            scales = plan_match.page_scales(page) if page is not None else None
            if not scales or max(scales) > MIN_DETAIL_PPF:
                continue
            words = callouts.display_words(page)
            segs = dark = None
            for c in callouts.any_callouts(words):
                target = sheets.get(normalize(c["sheet"]))
                there = open_page(target.document_id, target.page_number) if target is not None else None
                section = _read_sections(there).get(c["detail"]) if there is not None else None
                x, y = c["x"], c["y"]
                if not section or any(w[4].strip(".") == "SIM" and math.dist(((w[0] + w[2]) / 2, (w[1] + w[3]) / 2), (x, y)) <= 2 * SYMBOL_PT for w in words):
                    continue
                if segs is None:
                    segs, dark = _segs(page), _dark(sc.render(page))
                line = cut_line((x, y), segs)
                ppf = min(scales)
                drawn = walls(crossed(dark, *line), ppf) if line else []
                if not drawn or any(abs(s - t) < DIFF_IN for w in drawn for s in w for t in section["inches"]):
                    continue
                f = found.setdefault((row.id, target.id, c["detail"]), {
                    "row": row, "page": page, "target": target, "there": there, "section": section, "ppf": ppf, "at": []})
                f["at"].append((line, min((w[0] for w in drawn), key=lambda s: abs(s - section["inches"][0]))))
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Wall thickness on {page_label(row)}: could not read the drawing ({type(exc).__name__})")
    out = []
    for (_, _, detail), f in found.items():
        row, target, section, ppf = f["row"], f["target"], f["section"], f["ppf"]
        ref, plan = f"{detail}/{page_label(target)}", page_label(row)
        printed = " and ".join(_size(v) for v in dict.fromkeys(section["inches"]))
        plan_in = round(f["at"][0][1])
        evidence = []
        for (a, b), _ in f["at"][:4]:
            box = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
            evidence.append(_evidence(row, f["page"], box, ppf, f"{ref}: wall drawn about {plan_in}\"", "finding"))
        evidence.append(_evidence(target, f["there"], tuple(section["rect"]), ppf, f"{ref} {section['title']}: {printed}", "finding"))
        out.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, normalize(row.sheet_number or str(row.page_number)), normalize(target.sheet_number), detail),
            confidence="medium",
            subject=f"Wall at {ref}: {printed} in the section, about {plan_in}\" on {plan}"[:120],
            question=(f"{plan} draws the wall cut by section {ref} about {plan_in}\" thick. The section dimensions the wall "
                      f"{printed}. Which thickness is required?"),
            evidence=evidence,
            facts={"plan": plan, "detail": ref, "planInches": plan_in, "sectionInches": sorted(set(section["inches"]))},
        ))
    return out, notes
