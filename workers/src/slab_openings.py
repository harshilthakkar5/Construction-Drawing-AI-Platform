"""A slab opening the architectural plan dimensions that the structural plan of
the same floor leaves out, or draws another size. Read off both drawings, no model.

The 9361 garage: A1012-B .. A1016-B dimension a shaft beside stair 05 as
3'-4 1/2" x 1'-10 1/8" "OPNG" and S1002-B .. S1006-B draw a solid
post-tensioned slab there; S4001-1 says to notify the engineer of openings not
shown on the plans.

An ARCHITECTURAL opening counts only when it is a rectangle with both diagonals
drawn AND the sheet prints a length labelled OPNG / OPENING that measures one of
its sides, in line with it: a crossed box alone may be a skylight, a duct or a
shaft that starts on this floor. The two plans must be of one floor, print one
scale and line up by their grid names, and the structural plan must draw at
least one crossed opening where the architect does, which is what says it draws
its openings at all. An opening any structural sheet of that floor draws in its
own dark lines is not missing; one only in the pale architectural background
(S1003-1) is, though that sheet is not cited.
"""

from __future__ import annotations

import collections
import re
import statistics

import fitz

LABEL = re.compile(r"^(?:SLAB\s+|FLOOR\s+)?(?:OPN'?G|OPENING)\.?$", re.I)
_WORD = re.compile(r"\b(?:OPN'?G|OPENING)\b", re.I)
_P_LEVEL = re.compile(r"LEVEL P(\d+)$")
MIN_FT, MAX_FT = 1.0, 60.0
CORNER_PT = 2.0       # the two diagonals of one box end this close together
LENGTH_IN = 1.0       # a printed length measures a side drawn this close to it
SIZE_IN = 3.0         # the plans disagree on a size from here (geometry_checks' near miss)
LABEL_FT = 12.0       # a dimension string sits this close to what it measures
SHIFT_PT = 2.0
PAD_FT = 2.0
SAME_PLACE_FT = 1.0
PALE = 0.4            # a grey this light or lighter is another discipline's background
MAX_EVIDENCE = 6

Box = tuple[float, float, float, float]


def crossed_boxes(segs, ppf: float) -> list[Box]:
    """Rectangles marked by two full diagonals. `segs`: (x0, y0, x1, y1, …) display. Pure."""
    seen, down, up = set(), collections.defaultdict(list), []
    for x0, y0, x1, y1, *_ in segs:
        w, h = abs(x1 - x0), abs(y1 - y0)
        if not (MIN_FT * ppf <= w <= MAX_FT * ppf and MIN_FT * ppf <= h <= MAX_FT * ppf):
            continue
        box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        falls = (x1 - x0) * (y1 - y0) > 0
        key = (falls, *(round(v) for v in box))
        if key in seen:
            continue
        seen.add(key)
        if falls:
            down[(round(box[0] / 4), round(box[1] / 4))].append(box)
        else:
            up.append(box)
    out: list[Box] = []
    for b in up:
        i, j = round(b[0] / 4), round(b[1] / 4)
        if any(_close(b, d) for di in (-1, 0, 1) for dj in (-1, 0, 1) for d in down.get((i + di, j + dj), ())) \
                and not any(_close(b, o) for o in out):
            out.append(b)
    return out


def _close(a: Box, b: Box) -> bool:
    return all(abs(p - q) <= CORNER_PT for p, q in zip(a, b))


def labelled_sides(box: Box, labels, ppf: float) -> dict[str, float]:
    """{"w": inches, "h": inches}: the printed opening lengths that measure this
    box. `labels`: (x, y, 'h'|'v', inches), the text's direction being the way its
    dimension runs. Pure."""
    out = {}
    x0, y0, x1, y1 = box
    reach = LABEL_FT * ppf
    for x, y, way, inches in labels:
        side, along, off = ((x1 - x0, x0 <= x <= x1, max(y0 - y, y - y1)) if way == "h"
                            else (y1 - y0, y0 <= y <= y1, max(x0 - x, x - x1)))
        if along and off <= reach and abs(side / ppf * 12 - inches) <= LENGTH_IN:
            out["w" if way == "h" else "h"] = inches
    return out


def overlap(a: Box, b: Box) -> float:
    """Shared area as a share of the smaller box. Pure."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / smaller if w > 0 and h > 0 and smaller else 0.0


def outlined(box: Box, segs, ppf: float) -> bool:
    """Three or more of the box's sides are drawn. Pure."""
    tol = SIZE_IN / 12 * ppf
    sides = 0
    for at, lo, hi, i in ((box[1], box[0], box[2], 0), (box[3], box[0], box[2], 0),
                          (box[0], box[1], box[3], 1), (box[2], box[1], box[3], 1)):
        for s in segs:
            a, b, c, d = (s[0], s[2], s[1], s[3]) if i == 0 else (s[1], s[3], s[0], s[2])
            if abs(c - at) <= tol and abs(d - at) <= tol \
                    and min(max(a, b), hi) - max(min(a, b), lo) >= 0.8 * (hi - lo):
                sides += 1
                break
    return sides >= 3


def floor_of(text: str | None) -> str | None:
    """sheet_facts.level_in, also reading "7TH FLR" and "P2 FLR". Pure."""
    import sheet_facts

    t = re.sub(r"\bFLR\b", "FLOOR", " ".join((text or "").upper().split()))
    return sheet_facts.level_in(re.sub(r"\bP(\d+)\s+FLOOR\b", r"LEVEL P\1", t))


def same_floor(struct: str, arch: str, struct_floors: set[str]) -> bool:
    """One floor under two names: a garage's structural "P2 FLR" is its architect's
    "2ND FLR" only when the structural set has no level 2 of its own. Pure."""
    if struct == arch:
        return True
    m = _P_LEVEL.match(struct)
    return bool(m) and arch == f"LEVEL {m.group(1)}" and arch not in struct_floors


def shift(a, b) -> tuple[float, float] | None:
    """What moves sheet a's grid onto sheet b's: same-named lines, both ways, one
    offset. `a`, `b`: ({label: x}, {label: y}). Pure."""
    out = []
    for p, q in zip(a, b):
        d = [q[k] - p[k] for k in p if k in q]
        if len(d) < 2:
            return None
        m = statistics.median(d)
        if sum(abs(v - m) <= SHIFT_PT for v in d) < max(2, 0.8 * len(d)):
            return None
        out.append(m)
    return out[0], out[1]


def differences(arch: list[dict], struct: list[Box], segs, ppf: float) -> list[tuple[str, dict, Box | None]]:
    """("missing" | "size", the architect's opening, structure's box) for the
    openings the structural plan does not draw as dimensioned. `arch`:
    {box, w, h} already on the structural sheet. Pure."""
    out, agreed = [], 0
    for o in arch:
        at = max(struct, key=lambda b: overlap(o["box"], b), default=None)
        if at is None or overlap(o["box"], at) <= 0.5:
            if o.get("sides") and not outlined(o["box"], segs, ppf):
                out.append(("missing", o, None))
            continue
        off = [abs((at[i + 2] - at[i]) - (o["box"][i + 2] - o["box"][i])) / ppf * 12 for i in (0, 1)]
        if max(off) < SIZE_IN:
            agreed += 1
        elif any(v >= SIZE_IN and k in o.get("sides", {}) for v, k in zip(off, "wh")) and min(off) < SIZE_IN:
            out.append(("size", o, at))  # one side agrees: the same opening, drawn longer or shorter
    return out if agreed else []


def _pale(colour) -> bool:
    return bool(colour) and len(colour) == 3 and max(colour) - min(colour) < 0.05 and min(colour) >= PALE


def _segs(page) -> list[tuple]:
    """(x0, y0, x1, y1, pale) display."""
    a, b, c, d, e, f = page.rotation_matrix  # by hand: a Point per line end took seconds on a dense sheet
    out = []
    for path in page.get_cdrawings():
        pale = _pale(path.get("color") or path.get("fill"))
        for it in path["items"]:
            if it[0] == "l":
                (x0, y0), (x1, y1) = it[1], it[2]
                out.append((x0 * a + y0 * c + e, x0 * b + y0 * d + f, x1 * a + y1 * c + e, x1 * b + y1 * d + f, pale))
            elif it[0] == "re":
                r = fitz.Rect(it[1]) * page.rotation_matrix
                out += [(r.x0, r.y0, r.x1, r.y0, pale), (r.x0, r.y1, r.x1, r.y1, pale),
                        (r.x0, r.y0, r.x0, r.y1, pale), (r.x1, r.y0, r.x1, r.y1, pale)]
    return out


def _grid(page):
    """The page's grid, its bubbles drawn as rings of short lines included even
    when one stray curve bubble (a tag) made grid.styled_systems skip them."""
    import grid

    columns, rows = grid.page_grid(page)
    if len(columns) >= 2 and len(rows) >= 2:
        return columns, rows
    m = page.rotation_matrix
    return grid.axes([(label, *grid.centre(rect * m)) for label, rect, _ in
                      grid._ring_bubbles(page, page.get_text("words"))])


def _labels(page) -> list[tuple[float, float, str, float]]:
    """(x, y, direction, inches) of each length printed with OPNG / OPENING
    directly above or below it."""
    from pier_geometry import text_lines
    from rfi_review import parse_length

    lines = text_lines(page)
    lengths = [(r, way, v) for text, r, way in lines for v in [parse_length(text)] if v]
    out = []
    for text, r, way in lines:
        if not LABEL.match(text):
            continue
        size = r.height if way == "h" else r.width
        for q, q_way, v in lengths:
            if q_way != way:
                continue
            gap = max(q.y0 - r.y1, r.y0 - q.y1) if way == "h" else max(q.x0 - r.x1, r.x0 - q.x1)
            along = (abs((q.x0 + q.x1) - (r.x0 + r.x1)) if way == "h" else abs((q.y0 + q.y1) - (r.y0 + r.y1))) / 2
            if gap <= 1.5 * size and along <= size:
                out.append(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, way, v))
    return out


def _read(page) -> dict | None:
    import page_memo
    import plan_match

    def compute():
        scales = plan_match.page_scales(page)
        if not scales:
            return {}
        columns, rows = _grid(page)
        segs = _segs(page)
        return {"ppf": min(scales), "grid": [columns, rows], "segs": segs, "boxes": crossed_boxes(segs, min(scales)),
                "labels": _labels(page)}

    return page_memo.memo("slab_openings@1", page, compute) or None


def _evidence(row, page, box: Box, ppf: float, quote: str, role: str) -> dict:
    pad = PAD_FT * ppf
    r = fitz.Rect(box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad) * page.derotation_matrix
    return {"documentId": row.document_id, "pageNumber": row.page_number,
            "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
            "bbox": {"x": round(r.x0, 2), "y": round(r.y0, 2), "width": round(r.width, 2), "height": round(r.height, 2)},
            "chunkId": None, "quote": quote, "role": role}


def _place(box: Box, grid, ppf: float, places: list[tuple]) -> tuple:
    """(crossing, feet right, feet down of it, width ft, height ft), the same tuple
    for one opening on every sheet: `places` holds those met. Pure but for it."""
    from tag_lengths import near_grid

    c = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    at = near_grid(c, *grid)
    col, row = at.split("/", 1)
    new = (at, (c[0] - grid[0][col]) / ppf, (c[1] - grid[1][row]) / ppf, (box[2] - box[0]) / ppf, (box[3] - box[1]) / ppf)
    for p in places:
        if p[0] == at and all(abs(a - b) <= SAME_PLACE_FT for a, b in zip(p[1:], new[1:])):
            return p
    places.append(new)
    return new


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """slab_opening_conflict findings: one per opening, whatever number of floors
    it repeats on. A pair is read when either sheet is in `pages`."""
    from pier_geometry import fmt_inches
    from rfi_checks import Finding, fingerprint, page_label

    every = every or pages
    reviewed = {p.id for p in pages}
    speaks = {c.page_id for c in chunks if _WORD.search(c.text)}
    plans = [(p, floor_of(p.region_text)) for p in every if p.sheet_kind in (None, "plan", "enlarged_plan", "other")]
    # A page with no sheet number read was given its discipline by its neighbours.
    struct = [(p, f) for p, f in plans if f and p.sheet_number and p.discipline == "structural"]
    arch = [(p, f) for p, f in plans if f and p.discipline == "architectural" and p.id in speaks]
    names = {f for _, f in struct}
    found: dict[tuple, dict] = {}
    drawn: set[tuple] = set()  # (floor, place) some structural sheet draws as the architect does
    places: list[tuple] = []
    notes: list[str] = []
    for s, sf in struct:
        for a, af in arch:
            if not same_floor(sf, af, names) or not {s.id, a.id} & reviewed:
                continue
            try:
                ap = open_page(a.document_id, a.page_number)
                sp = open_page(s.document_id, s.page_number)
                ar = _read(ap) if ap is not None else None
                if not ar or not ar["labels"]:
                    continue
                sr = _read(sp) if sp is not None else None
            except Exception as exc:  # one unreadable drawing is a note, never a failed scan
                notes.append(f"Slab openings on {page_label(a)}: could not read the drawing ({type(exc).__name__})")
                continue
            if not sr or ar["ppf"] != sr["ppf"]:
                continue
            move = shift(ar["grid"], sr["grid"])
            if move is None:
                continue
            ppf, (dx, dy) = ar["ppf"], move
            here = [{"box": (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy), "on_arch": b,
                     "sides": labelled_sides(b, ar["labels"], ppf)} for b in ar["boxes"]]
            diffs = differences(here, sr["boxes"], sr["segs"], ppf)
            wrong = {id(o) for _, o, _ in diffs}
            own = [g for g in sr["segs"] if not g[4]]
            for o in here:
                o["place"] = _place(o["box"], sr["grid"], ppf, places)
                if id(o) not in wrong and outlined(o["box"], own, ppf):
                    drawn.add((sf, o["place"]))
            for kind, o, at in diffs:
                f = found.setdefault((kind, o["place"]), {"sides": {}, "pairs": []})
                f["sides"].update(o["sides"])
                f["pairs"].append((sf, a, ap, o["on_arch"], s, sp, at or o["box"], ppf, at))
    out = []
    for (kind, place), f in sorted(found.items(), key=lambda kv: str(kv[0])):
        pairs = [p for p in f["pairs"] if (p[0], place) not in drawn]
        if not pairs:
            continue
        at = place[0]
        _, _, _, box, _, _, _, ppf, theirs = pairs[0]
        dims = " x ".join(fmt_inches(f["sides"].get(k) or round((box[i + 2] - box[i]) / ppf * 12))
                          for i, k in enumerate("wh"))
        evidence, seen = [], set()
        for _, a, ap, on_arch, s, sp, on_struct, ppf, _ in pairs:
            for row, page, b, quote, role in ((s, sp, on_struct, "no opening drawn here" if kind == "missing"
                                               else "opening drawn another size", "finding"),
                                              (a, ap, on_arch, f"opening {dims}", "context")):
                if row.id not in seen and len(evidence) < MAX_EVIDENCE:
                    seen.add(row.id)
                    evidence.append(_evidence(row, page, b, ppf, quote, role))
        a_names = ", ".join(dict.fromkeys(page_label(p[1]) for p in pairs))
        s_names = ", ".join(dict.fromkeys(page_label(p[4]) for p in pairs))
        where = f" near grid {at}"
        if kind == "missing":
            subject = f"Slab opening{where} not on the structural plan"
            question = (f"{a_names} dimension{'s' if ',' not in a_names else ''} a {dims} opening in the slab{where}. "
                        f"{s_names} draw{'s' if ',' not in s_names else ''} no opening there. Is the opening required, "
                        f"and if so what reinforcing goes around it?")
        else:
            drawn_size = " x ".join(fmt_inches(round((theirs[i + 2] - theirs[i]) / ppf * 12)) for i in (0, 1))
            subject = f"Slab opening{where} sized differently by architect and structure"
            question = (f"{a_names} dimension{'s' if ',' not in a_names else ''} the slab opening{where} {dims}. "
                        f"{s_names} draw{'s' if ',' not in s_names else ''} it about {drawn_size}. "
                        f"Which size and edge location govern?")
        out.append(Finding(
            check_type="slab_opening_conflict",
            fingerprint=fingerprint("slab_opening_conflict", kind, str(at), *(str(round(v)) for v in place[1:])),
            confidence="medium", subject=subject[:120], question=question, evidence=evidence,
            facts={"kind": kind, "grid": at, "opening": dims, "architectural": a_names, "structural": s_names},
        ))
    return out, notes
