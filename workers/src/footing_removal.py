"""Slab to be removed for a new footing, shown narrower than the footing. Read
off both drawings, no model.

Madison 9782 Parks, bidder Q50 ("new footings are 2'-0\" and 4'-0\" wide but demo
is shown 2'-7\" wide"): AD101 hatches 2'-8" strips of floor to remove, and S100
puts 4'-0" wall footings on the same centre lines. A strip WIDER than its footing
is ordinary working room and says nothing.

A strip is a hatched band between two dashed lines on the demolition plan; its
footing is the band between two dashed lines on the foundation plan with the same
centre line. The sheets may number their grids differently (these do, by one
line), so they are never lined up by grid names across disciplines: the
demolition plan is laid on the architect's own floor plan by name, and that plan
on structure's by the walls (wall_layout.shift).
"""

from __future__ import annotations

import bisect
import collections
import re

CHECK = "footing_removal_narrow"
_DEMO = re.compile(r"\bDEMO(?:LITION)?\b[^\n]{0,20}\bPLAN\b", re.I)
_REMOVE = re.compile(r"\bREMOV(?:E|AL|ED)\b[^.]{0,60}\bSLAB\b|\bSLAB\b[^.]{0,60}\bREMOV", re.I | re.S)
_TITLE = re.compile(r"^(?!.*\b(?:SEE|REFER|PER|ON)\b).{0,25}\bFOUNDATION PLAN\b.{0,15}$", re.I | re.M)
_NUMBER = re.compile(r"[A-Z]{1,3}[-.]?\d[-.\dA-Z]{0,7}")
MIN_FT, MAX_FT = 1.0, 10.0      # a wall footing's width, and a strip's
MIN_RUN_FT = 6.0                # they run together at least this far
CENTRE_FT = 0.5                 # one centre line
SHORT_FT = 0.5                  # narrower by this much is not a drafting rounding
MIN_DASHES, MAX_DASH_PT, MAX_SPACE_PT = 4, 22.0, 9.0
MAX_PLANS = 10                  # shortcut: floor plans tried for lining up; more when a set needs it
MIN_HATCH = 5                   # slanted lines crossing a hatched strip
DARK = 0.3

# (0 = along x | 1 = along y, near line, far line, start, end)
Band = tuple[int, float, float, float, float]


def foundation_plan(row, page) -> bool:
    from pier_caps import is_foundation

    return bool(_TITLE.search(page.get_text())) or is_foundation(row.region_text, page)


def dashed(segs, grid=({}, {})) -> list[tuple[int, float, float, float]]:
    """(axis, at, start, end) of the dashed lines drawn as separate dashes, the
    grid's own left out. Pure."""
    rows = collections.defaultdict(set)
    for x0, y0, x1, y1, *_ in segs:
        if abs(y0 - y1) < 0.2 and abs(x1 - x0) <= MAX_DASH_PT:
            rows[0, round(y0 * 2) / 2].add((min(x0, x1), max(x0, x1)))
        elif abs(x0 - x1) < 0.2 and abs(y1 - y0) <= MAX_DASH_PT:
            rows[1, round(x0 * 2) / 2].add((min(y0, y1), max(y0, y1)))
    out = []
    for (axis, at), dashes in rows.items():
        if any(abs(at - line) <= 1 for line in grid[1 - axis].values()):
            continue
        run: list = []
        for d in [*sorted(dashes), (float("inf"), float("inf"))]:
            if run and not 1 <= d[0] - run[-1][1] <= MAX_SPACE_PT:
                if len(run) >= MIN_DASHES:
                    out.append((axis, at, run[0][0], run[-1][1]))
                run = []
            run.append(d)
    return out


def bands(lines, ppf: float) -> list[Band]:
    """Two dashed lines a footing's width apart, along the length both run. Pure."""
    out = []
    lines = sorted(lines)
    for axis, p, a, b in lines:
        for i in range(bisect.bisect_left(lines, (axis, p + MIN_FT * ppf)), len(lines)):
            other, q, c, d = lines[i]
            if other != axis or q - p > MAX_FT * ppf:
                break
            lo, hi = max(a, c), min(b, d)
            if hi - lo >= MIN_RUN_FT * ppf:
                out.append((axis, p, q, lo, hi))
    return out


def slanted(segs) -> tuple[list, list]:
    """The middles of the slanted lines as sorted (across, along), one list per
    band axis. Pure."""
    middles = [((x0 + x1) / 2, (y0 + y1) / 2) for x0, y0, x1, y1, *_ in segs
               if abs(x0 - x1) >= 1 and abs(y0 - y1) >= 1]
    return sorted((y, x) for x, y in middles), sorted(middles)


def hatched(band: Band, middles: tuple[list, list]) -> bool:
    """Slanted lines run across it (`middles`: from `slanted`). Pure."""
    axis, p, q, lo, hi = band
    n = 0
    for i in range(bisect.bisect_left(middles[axis], (p,)), len(middles[axis])):
        across, along = middles[axis][i]
        if across > q or n >= MIN_HATCH:
            break
        n += lo <= along <= hi
    return n >= MIN_HATCH


def narrow(footings: list[Band], strips: list[Band], ppf: float) -> list[tuple[Band, Band]]:
    """(footing, strip) for the strips narrower than the footing on their centre
    line. The narrowest band there is the footing (a wider one has paired its edge
    with a grid line), and the widest strip on it is what is removed. Pure."""
    def on(a, b):
        return (a[0] == b[0] and abs(a[1] + a[2] - b[1] - b[2]) / 2 <= CENTRE_FT * ppf
                and min(a[4], b[4]) - max(a[3], b[3]) >= MIN_RUN_FT * ppf)

    def size(b):
        return b[2] - b[1]

    # A hatched demolition sheet holds up to 19,000 strips, so only those on the
    # same centre line are held against a footing.
    lines = sorted((s[0], (s[1] + s[2]) / 2, i) for i, s in enumerate(strips))
    near = {}  # strip -> the narrowest footing on it
    widest = {}
    for footing in footings:
        middle = (footing[1] + footing[2]) / 2
        for k in range(bisect.bisect_left(lines, (footing[0], middle - CENTRE_FT * ppf - 1)), len(lines)):
            axis, at, i = lines[k]
            if axis != footing[0] or at > middle + CENTRE_FT * ppf + 1:
                break
            if on(footing, strips[i]):
                widest[footing] = max(widest.get(footing, 0), size(strips[i]))
                if i not in near or size(footing) < size(near[i]):
                    near[i] = footing
    out = {}
    for i, footing in sorted(near.items()):
        if size(footing) - widest[footing] >= SHORT_FT * ppf:
            out.setdefault(footing[:3], (footing, strips[i]))
    return list(out.values())


def named(a: dict[str, float], b: dict[str, float]) -> float | None:
    """One discipline's grid laid on another of its sheets by line name. At least
    half the shared lines must agree: a sheet of two views names some twice. Pure."""
    moves = [b[k] - a[k] for k in a if k in b]
    best = max(([m for m in moves if abs(m - at) <= 1.5] for at in moves), key=len, default=[])
    return sum(best) / len(best) if len(best) >= 3 and 2 * len(best) >= len(moves) else None


def _move(demo_grid, arch_pages, struct, ppf, once):
    """What moves the demolition plan onto the foundation plan, or None."""
    import page_memo
    import slab_openings
    import wall_layout

    def key_of(page):
        return page_memo.key_of(page) or (id(page.parent), page.parent.name, page.number)

    def walls(page):
        def read():
            sheet = wall_layout._read(page)
            return sheet and sheet["ppf"] == ppf and wall_layout.walls_of(sheet["lines"], ppf)
        return once(("walls", ppf, key_of(page)), read)

    here = key_of(struct)
    for arch in arch_pages:
        key = key_of(arch)
        first = [named(a, b) for a, b in zip(demo_grid, once(("grid", key), lambda: slab_openings._grid(arch)))]
        second = None not in first and once(("shift", here, key), lambda: walls(arch) and wall_layout.shift(
            walls(arch), walls(struct), ppf))
        if second:
            return first[0] + second[0], first[1] + second[1]
    return None


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """footing_removal_narrow findings, one per pair of plans. The foundation
    plan must be in `pages`; the demolition and floor plans may be in `every`."""
    import plan_match
    from pier_geometry import fmt_inches
    from rfi_checks import Finding, fingerprint, normalize, page_label
    from slab_openings import _evidence, _grid, _segs
    from tag_lengths import near_grid

    said = collections.defaultdict(str)
    for c in chunks:
        said[c.page_id] += "\n" + c.text
    rows = every or pages
    own = ("architectural", "structural")
    demos = [r for r in rows if r.discipline in own and _DEMO.search(said[r.id]) and _REMOVE.search(said[r.id])]
    out, notes = [], []
    if not demos:
        return out, notes
    # Every foundation plan is held against every demolition plan, so what one
    # sheet says is read once: 8981 has 10 of one and 20 of the other, and one
    # demolition sheet of 183,000 lines takes 15 s.
    cache: dict = {}

    def once(key, compute):
        if key not in cache:
            cache[key] = compute()
        return cache[key]

    def strips_of(d, ppf):
        """(page, its grid, the strips it removes); no strips at another scale."""
        demo = open_page(d.document_id, d.page_number)
        if demo is None or ppf not in (plan_match.page_scales(demo) or []):
            return None, None, []
        segs, lines = _segs(demo), _grid(demo)
        middles = slanted(segs)
        return demo, lines, [b for b in bands(dashed(segs, lines), ppf) if hatched(b, middles)]

    archs = [r for r in rows if r.discipline == "architectural" and r.sheet_kind == "plan" and r not in demos]
    for s in pages:
        if s.discipline != "structural" or s.sheet_kind not in (None, "plan", "other") or s in demos:
            continue
        try:
            page = open_page(s.document_id, s.page_number)
            if page is None or not foundation_plan(s, page):
                continue
            ppf = min(plan_match.page_scales(page) or [0])
            grid = _grid(page)
            footings = bands(dashed([g for g in _segs(page) if not g[4]], grid), ppf) if ppf else []
            for d in demos if footings else []:
                demo, lines, strips = once(("strips", d.id, ppf), lambda: strips_of(d, ppf))
                move = strips and _move(lines, (p for r in archs[:MAX_PLANS] for p in [open_page(r.document_id, r.page_number)] if p), page, ppf, once)
                if not move:
                    continue
                dx, dy = move
                moved = [(i, p + (dy, dx)[i], q + (dy, dx)[i], lo + move[i], hi + move[i]) for i, p, q, lo, hi in strips]
                pairs = narrow(footings, moved, ppf)
                if not pairs:
                    continue
                # a sheet number the title-block step could not file ("AD101") is still in its box
                title = (d.region_text or "").strip()
                demo_name = title if not d.sheet_number and _NUMBER.fullmatch(title) else page_label(d)

                def box(b):
                    return (b[3], b[1], b[4], b[2]) if b[0] == 0 else (b[1], b[3], b[2], b[4])

                def width(b):
                    return fmt_inches(round((b[2] - b[1]) / ppf * 12))

                evidence, said_at = [], []
                for f, strip in pairs:
                    x0, y0, x1, y1 = box(f)
                    at = near_grid(((x0 + x1) / 2, (y0 + y1) / 2), *grid) if all(grid) else None
                    said_at.append(f"{width(f)} footing{f' near {at}' if at else ''} against {width(strip)} removed")
                    evidence.append(_evidence(s, page, box(f), ppf, f"footing {width(f)} wide", "finding"))
                    x0, y0, x1, y1 = box(strip)
                    evidence.append(_evidence(d, demo, (x0 - dx, y0 - dy, x1 - dx, y1 - dy), ppf,
                                              f"slab removal {width(strip)} wide", "context"))
                said_at = list(dict.fromkeys(said_at))
                out.append(Finding(
                    check_type=CHECK,
                    fingerprint=fingerprint(CHECK, normalize(s.sheet_number or str(s.page_number)), normalize(demo_name)),
                    confidence="medium",
                    subject=f"Slab removal on {demo_name} narrower than the new footings on {page_label(s)}"[:120],
                    question=(f"{demo_name} shows less slab removed than the new footings on {page_label(s)} need: "
                              f"{'; '.join(said_at[:4])}. What width of slab is to be removed for these footings?"),
                    evidence=evidence[:10],
                    facts={"plan": page_label(s), "demolition": demo_name, "places": said_at},
                ))
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Slab removal against {page_label(s)}: could not read the drawing ({type(exc).__name__})")
    return out, notes
