"""A wall the structural plan draws that the architect's floor plan does not.
Read off both drawings, no model.

Madison 9782 Parks, bidder Q51 ("wall layout between structural and
architectural do not match"; the architect's governs): S100 draws a masonry wall
with a doorway across LOCKERS 103, and A101 has one open room there.

What counts is a wall WITH AN OPENING on the structural plan: two lengths of one
wall, each capped at its free end, facing each other across a doorway and each
running back into a wall the architect does draw. One length alone is a pilaster,
and a foundation wall runs on under a door the architect leaves open, so neither
says anything. The two sheets are lined up by the walls themselves (their grids
may be numbered differently, as here), and nothing is read unless most of the
structural plan's walls land on the architect's. A wall any architectural plan
that lines up draws is not missing.
"""

from __future__ import annotations

import bisect
import collections
import statistics

import fitz

MIN_WALL_IN, MAX_WALL_IN = 5.5, 16.5
MIN_LONG_FT = 2.5               # a wall long enough to line two sheets up by
MIN_GAP_FT, MAX_GAP_FT = 2.5, 12.0  # a doorway
MIN_SLENDER = 2.0               # a length under twice the wall's thickness is a pilaster
BIN_PT = 3.0
MIN_VOTES, MARGIN = 20, 3       # the best shift against the next
MIN_SHARE = 0.6                 # most of structure's wall length is on the architect's plan
NEAR_IN = 6.0                   # a wall line this close is the same wall
DRAWN = 0.05                    # any more of its length drawn: the architect shows something
WEIGHT = 0.6                    # a line this share of the walls' own line weight is a wall line
DARK = 0.3

# (0 = along x | 1 = along y, near face, far face, start, end, line weight)
Wall = tuple[int, float, float, float, float, float]
Lines = tuple[list, list]       # ([(y, x0, x1, weight)], [(x, y0, y1, weight)])


def walls_of(lines: Lines, ppf: float, min_ft: float = 1.0) -> list[Wall]:
    """Pairs of parallel lines a wall's thickness apart. Pure."""
    out = set()
    for axis in (0, 1):
        rows = sorted(lines[axis])
        for i, (p, a, b, w) in enumerate(rows):
            for q, c, d, w2 in rows[i + 1:]:
                thick = (q - p) / ppf * 12
                if thick > MAX_WALL_IN:
                    break
                s, e = max(a, c), min(b, d)
                if thick >= MIN_WALL_IN and e - s >= min_ft * ppf:
                    out.add((axis, p, q, s, e, min(w, w2)))
    return sorted(out)


def shift(arch: list[Wall], struct: list[Wall], ppf: float) -> tuple[float, float] | None:
    """What moves the architect's walls onto structure's: walls of one thickness
    and length vote. Pure. None when no shift clearly wins."""
    here = {tuple(round(v) for v in w[:5]) for w in arch} & {tuple(round(v) for v in w[:5]) for w in struct}
    arch, struct = ([w for w in ws if w[4] - w[3] >= MIN_LONG_FT * ppf and tuple(round(v) for v in w[:5]) not in here]
                    for ws in (arch, struct))  # `here`: the title block and frame, the same on every sheet
    votes: collections.Counter = collections.Counter()
    by_length = [sorted((w for w in arch if w[0] == i), key=lambda w: w[4] - w[3]) for i in (0, 1)]
    lengths = [[w[4] - w[3] for w in ws] for ws in by_length]
    for s in struct:
        size, near = s[4] - s[3], ppf * 2 / 3
        for a in by_length[s[0]][bisect.bisect_left(lengths[s[0]], size - near):bisect.bisect_right(lengths[s[0]], size + near)]:
            if abs((s[2] - s[1]) - (a[2] - a[1])) > ppf / 6:
                continue
            across = (s[1] + s[2] - a[1] - a[2]) / 2
            for i in (3, 4):
                along = s[i] - a[i]
                x, y = (along, across) if s[0] == 0 else (across, along)
                votes[round(x / BIN_PT), round(y / BIN_PT)] += 1
    if not votes:
        return None

    def total(k):
        return sum(votes.get((k[0] + i, k[1] + j), 0) for i in (-1, 0, 1) for j in (-1, 0, 1))

    best = max(votes, key=total)
    other = max((total(k) for k in votes if max(abs(k[0] - best[0]), abs(k[1] - best[1])) > 2), default=0)
    if total(best) < max(MIN_VOTES, MARGIN * other):
        return None
    return best[0] * BIN_PT, best[1] * BIN_PT


def _covered(rows, at: float, lo: float, hi: float, tol: float) -> float:
    """Share of lo..hi some line within `tol` of `at` runs along. Pure."""
    total, end = 0.0, lo
    for a, b in sorted((max(a, lo), min(b, hi)) for p, a, b, _ in rows if abs(p - at) <= tol and min(b, hi) > max(a, lo)):
        a = max(a, end)
        if b > a:
            total, end = total + b - a, b
    return total / (hi - lo)


def with_openings(walls: list[Wall], lines: Lines, ppf: float) -> list[tuple[Wall, Wall, list, list]]:
    """(length, the one facing it across a doorway, the walls each runs back
    into) read off one sheet. Pure."""
    def capped(w, end):
        return any(abs(p - end) <= 1 and a <= w[1] + 1 and b >= w[2] - 1 and b - a <= w[2] - w[1] + 3
                   for p, a, b, _ in lines[1 - w[0]])

    def into(w, end):
        return [o for o in walls if o[0] != w[0] and min(abs(end - o[1]), abs(end - o[2])) <= 2
                and o[3] <= w[2] + 2 and o[4] >= w[1] - 2]

    slender = [w for w in walls if w[4] - w[3] >= MIN_SLENDER * (w[2] - w[1])]
    out = []
    for a in slender:
        for b in slender:
            if a[0] == b[0] and abs(a[1] - b[1]) <= 1 and abs(a[2] - b[2]) <= 1 \
                    and MIN_GAP_FT * ppf <= b[3] - a[4] <= MAX_GAP_FT * ppf and capped(a, a[4]) and capped(b, b[3]):
                back = into(a, a[3]), into(b, b[4])
                if all(back):
                    out.append((a, b, *back))
    return out


def missing(sheet: dict, arch: Lines, arch_walls: list[Wall] | None = None) -> tuple[list[tuple[Wall, Wall]], tuple[float, float]] | None:
    """([(length, length facing it)], shift): structure's walls with an opening
    that the architect's plan leaves blank. None: the sheets do not line up. Pure."""
    ppf, walls = sheet["ppf"], sheet["walls"]
    move = shift(walls_of(arch, ppf) if arch_walls is None else arch_walls, walls, ppf)
    if move is None:
        return None
    on = [[(p + move[1 - i], a + move[i], b + move[i], w) for p, a, b, w in arch[i]] for i in (0, 1)]
    tol = NEAR_IN / 12 * ppf
    long = [w for w in walls if w[4] - w[3] >= MIN_LONG_FT * ppf]
    weights = [max(near) for w in long
               for near in [[r[3] for r in on[w[0]] if min(abs(r[0] - w[1]), abs(r[0] - w[2])) <= tol / 2
                             and min(r[2], w[4]) - max(r[1], w[3]) > (w[4] - w[3]) / 2]] if near]
    if not weights:
        return None
    weight = WEIGHT * statistics.median(weights)
    on = [[r for r in rows if r[3] >= weight] for rows in on]
    own = WEIGHT * statistics.median(w[5] for w in long)
    share = {w: max(_covered(on[w[0]], w[i], w[3], w[4], tol) for i in (1, 2)) for w in walls if w[5] >= own}
    if sum(v * (w[4] - w[3]) for w, v in share.items()) < MIN_SHARE * sum(w[4] - w[3] for w in share):
        return None
    return [(a, b) for a, b, *back in sheet["openings"]
            if share.get(a, 1) <= DRAWN and share.get(b, 1) <= DRAWN
            and all(any(share.get(o, 0) > 0.5 for o in walls_) for walls_ in back)], move


def _lines(page) -> Lines:
    """The page's dark, unbroken straight lines along the sheet, in display space."""
    a, b, c, d_, e, f = page.rotation_matrix
    out: Lines = ([], [])
    for d in page.get_cdrawings():
        colour = d.get("color")
        if not colour or max(colour) > DARK or (d.get("dashes") or "[] 0") != "[] 0":
            continue
        weight = d.get("width") or 0.0
        for it in d["items"]:
            if it[0] == "l":
                sides = [(it[1], it[2])]
            elif it[0] == "re":
                r = fitz.Rect(it[1])
                sides = [(r.tl, r.tr), (r.bl, r.br), (r.tl, r.bl), (r.tr, r.br)]
            else:
                continue
            for (px, py), (qx, qy) in sides:
                x0, y0, x1, y1 = px * a + py * c + e, px * b + py * d_ + f, qx * a + qy * c + e, qx * b + qy * d_ + f
                if abs(y0 - y1) < 0.3 and abs(x0 - x1) > 2:
                    out[0].append((y0, min(x0, x1), max(x0, x1), weight))
                elif abs(x0 - x1) < 0.3 and abs(y0 - y1) > 2:
                    out[1].append((x0, min(y0, y1), max(y0, y1), weight))
    return out


def _read(page) -> dict | None:
    import page_memo
    import plan_match

    def compute():
        scales = plan_match.page_scales(page)
        return {"ppf": min(scales), "lines": _lines(page)} if scales else {}

    return page_memo.memo("wall_layout@1", page, compute) or None


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """wall_layout_conflict findings, one per wall. The structural sheet and one
    architectural plan must be in `pages`; `every` holds the other plans, any of
    which may draw the wall."""
    from pier_geometry import fmt_inches
    from rfi_checks import Finding, fingerprint, page_label
    from slab_openings import _evidence, _grid, floor_of
    from tag_lengths import near_grid

    def plans(rows, discipline):
        return [p for p in rows if p.discipline == discipline and p.sheet_number and p.sheet_kind in (None, "plan", "enlarged_plan", "other")]

    notes: list[str] = []

    sheets: dict[str, dict | None] = {}

    def read(row):
        """One sheet's lines and walls, kept for the run: every structural plan is laid over every architectural one."""
        if row.id not in sheets:
            page = open_page(row.document_id, row.page_number)
            got = _read(page) if page is not None else None
            sheets[row.id] = {**got, "walls": walls_of(got["lines"], got["ppf"])} if got else None
        return sheets[row.id]

    out, reported = [], set()
    for s in plans(pages, "structural"):
        floor = floor_of(s.region_text)

        def compare(a, sheet):
            """`missing` of the pair, None when they say nothing about each other."""
            if floor and floor_of(a.region_text) not in (None, floor):
                return None
            other = read(a)
            return missing(sheet, other["lines"], other["walls"]) if other and other["ppf"] == sheet["ppf"] else None

        try:
            sheet = read(s)
            if not sheet:
                continue
            sheet = {**sheet, "openings": with_openings(sheet["walls"], sheet["lines"], sheet["ppf"])}
            if not sheet["openings"]:
                continue
            near = plans(pages, "architectural")
            hits = [(a, *got) for a in near for got in [compare(a, sheet)] if got]
            walls = [w for _, pairs, _ in hits for w in pairs]
            walls = [w for w in dict.fromkeys(walls) if all(w in pairs for _, pairs, _ in hits)]
            if not walls:
                continue
            done = {a.id for a in near}
            for a in plans(every or pages, "architectural"):
                got = None if a.id in done else compare(a, sheet)
                walls = [w for w in walls if got is None or w in got[0]]
            page = open_page(s.document_id, s.page_number)
            grid = _grid(page)
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Wall layout on {page_label(s)}: could not read the drawing ({type(exc).__name__})")
            continue
        a, _, (dx, dy) = hits[0]
        ppf = sheet["ppf"]
        for first, second in walls:
            across, along = (first[1], second[2]), (first[3], second[4])
            box = (along[0], across[0], along[1], across[1]) if first[0] == 0 else (across[0], along[0], across[1], along[1])
            at = near_grid(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), *grid) if all(grid) else None
            key = (s.sheet_number, *(round(v / ppf) for v in box))
            if key in reported:
                continue
            reported.add(key)
            thick, gap = round((first[2] - first[1]) / ppf * 12), fmt_inches(round((second[3] - first[4]) / ppf * 12))
            where = f" near grid {at}" if at else ""
            on_arch = (box[0] - dx, box[1] - dy, box[2] - dx, box[3] - dy)
            out.append(Finding(
                check_type="wall_layout_conflict",
                fingerprint=fingerprint("wall_layout_conflict", *(str(v) for v in key)),
                confidence="medium",
                subject=f"Wall{where} on {s.sheet_number} not on the architectural plan"[:120],
                question=(f"{page_label(s)} draws a wall about {thick}\" thick{where}, with an opening about {gap} wide. "
                          f"{page_label(a)} draws no wall there. Is the wall required, and which layout governs?"),
                evidence=[_evidence(s, page, box, ppf, "wall with an opening drawn here", "finding"),
                          _evidence(a, open_page(a.document_id, a.page_number), on_arch, ppf, "no wall drawn here", "context")],
                facts={"grid": at, "structural": page_label(s), "architectural": page_label(a), "opening": gap},
            ))
    return out, notes
