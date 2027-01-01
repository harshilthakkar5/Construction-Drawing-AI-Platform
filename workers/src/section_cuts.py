"""A foundation wall with no section cut through it, read off the plan's
drawing, no model.

Warner Park (Madison 9502) bidder Q35/Q36: S200 cuts sections through nearly
every foundation wall (1/S800, 3/S800, 12/S800 SIM …), but the wall along
column line 1 between EH and EK, and the one along EK, have none — so the
bidders could not tell the wall's type, thickness or footing.

Walls are read from the RENDERED page, because S200 draws its walls as raster
tiles under vector notes: two long parallel dark lines 4"–24" apart at the
printed scale, light between them (a filled bar is a title-block band, not a
wall), merged into straight runs and split where another wall meets them. A run
is cut when a section/detail symbol sits within NEAR_FT of it. Only on a
foundation plan that cuts most of its walls: a plan with one typical section
for every wall is not missing anything, so the run must be the odd one out.
"""

from __future__ import annotations

import math
import re

import fitz

ZOOM = 2.0                  # render px per point
MIN_PIECE_FT = 3.0          # a wall line at least this long
MIN_WALL_IN, MAX_WALL_IN = 4.0, 24.0
MIN_RUN_FT = 12.0           # shorter runs are returns and pilasters
NEAR_FT = 8.0               # a section symbol this close cuts the run
SAME_LINE_FT = 1.0          # two pieces of one straight wall sit this close to one line
OPENING_FT = 14.0           # and are parted by no more than an overhead door
TYP_PT = 40.0               # a TYP printed this close to a section symbol belongs to it
JOIN_FT = 2.0               # another wall ending this close splits a run
MIN_RUNS = 4
MIN_CUT_SHARE = 0.6         # the plan cuts at least this share of its runs
MIN_SYMBOLS = 3
PAD_FT = 3.0
MARK = re.compile(r"^[A-Z]{1,2}\d{1,3}[A-Z]?$")
EXISTING = re.compile(r"^(EXISTING|EXIST\.?|EX\.?|\(E\))$", re.I)
EXISTING_FT = 6.0           # an EXISTING label this close: the wall is not new work
FRAME_SHARE = 0.75          # a "wall" this much of the sheet long is the drawing's frame
_NOT_A_PLAN = re.compile(r"\b(?:SECTIONS?|ELEVATIONS?)\b", re.I)
LEADER_START_PT = 30.0      # a leader starts this close to its label's text line

Seg = tuple[tuple[float, float], tuple[float, float]]


def _angle(a: Seg) -> float:
    (x0, y0), (x1, y1) = a
    return math.atan2(y1 - y0, x1 - x0) % math.pi


def _same_angle(a: float, b: float, tol: float) -> bool:
    d = abs(a - b)
    return min(d, math.pi - d) <= tol


def wall_pieces(lines: list[Seg], ppf: float, dark_inside) -> list[Seg]:
    """Centre lines of pairs of parallel lines a wall's thickness apart,
    overlapping at least MIN_PIECE_FT. `dark_inside(seg)` says the gap is
    filled. Pure over its inputs."""
    lo, hi = MIN_WALL_IN / 12 * ppf, MAX_WALL_IN / 12 * ppf
    angs = [_angle(s) for s in lines]
    out = []
    for i, a in enumerate(lines):
        ux, uy = math.cos(angs[i]), math.sin(angs[i])
        nx, ny = -uy, ux
        (ax, ay), (bx, by) = a
        ta = sorted([0.0, (bx - ax) * ux + (by - ay) * uy])
        for j in range(i + 1, len(lines)):
            if not _same_angle(angs[i], angs[j], 0.01):
                continue
            (cx, cy), (dx, dy) = lines[j]
            off = ((cx - ax) * nx + (cy - ay) * ny + (dx - ax) * nx + (dy - ay) * ny) / 2
            if not lo <= abs(off) <= hi:
                continue
            tb = sorted([(cx - ax) * ux + (cy - ay) * uy, (dx - ax) * ux + (dy - ay) * uy])
            s0, s1 = max(ta[0], tb[0]), min(ta[1], tb[1])
            if s1 - s0 < MIN_PIECE_FT * ppf:
                continue
            m = off / 2
            seg = ((ax + ux * s0 + nx * m, ay + uy * s0 + ny * m), (ax + ux * s1 + nx * m, ay + uy * s1 + ny * m))
            if not dark_inside(seg):
                out.append(seg)
    return out


def runs_of(pieces: list[Seg], ppf: float) -> list[Seg]:
    """Collinear pieces (one wall's two or three lines, a wall broken by a
    note) merged into straight runs. Pure."""
    parent = list(range(len(pieces)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    angs = [_angle(p) for p in pieces]
    for i, a in enumerate(pieces):
        ux, uy = math.cos(angs[i]), math.sin(angs[i])
        nx, ny = -uy, ux
        (ax, ay), (bx, by) = a
        ta = sorted([0.0, (bx - ax) * ux + (by - ay) * uy])
        for j in range(i + 1, len(pieces)):
            if not _same_angle(angs[i], angs[j], 0.02):
                continue
            (cx, cy), (dx, dy) = pieces[j]
            if abs((cx - ax) * nx + (cy - ay) * ny) > ppf:
                continue
            tb = sorted([(cx - ax) * ux + (cy - ay) * uy, (dx - ax) * ux + (dy - ay) * uy])
            if max(ta[0], tb[0]) - min(ta[1], tb[1]) <= JOIN_FT * ppf:
                parent[root(i)] = root(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(pieces)):
        groups.setdefault(root(i), []).append(i)
    out = []
    for members in groups.values():
        (ax, ay), _ = pieces[members[0]]
        a = angs[members[0]]
        ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
        ts = [(x - ax) * ux + (y - ay) * uy for k in members for (x, y) in pieces[k]]
        m = sum((pieces[k][0][0] - ax) * nx + (pieces[k][0][1] - ay) * ny for k in members) / len(members)
        t0, t1 = min(ts), max(ts)
        out.append(((ax + ux * t0 + nx * m, ay + uy * t0 + ny * m), (ax + ux * t1 + nx * m, ay + uy * t1 + ny * m)))
    return out


def _along(p: tuple[float, float], run: Seg) -> tuple[float, float]:
    """(position along the run from its start, distance off its line)."""
    (x0, y0), (x1, y1) = run
    length = math.dist(*run)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    return (p[0] - x0) * ux + (p[1] - y0) * uy, abs((p[0] - x0) * -uy + (p[1] - y0) * ux)


def split_at_joins(runs: list[Seg], ppf: float) -> list[Seg]:
    """Each run cut where another run ends against it (a T): a section on one
    side of a crossing wall says nothing about the other side. Pure."""
    out = []
    for i, run in enumerate(runs):
        length = math.dist(*run)
        cuts = []
        for j, other in enumerate(runs):
            if j == i or _same_angle(_angle(run), _angle(other), 0.2):
                continue
            for end in other:
                t, off = _along(end, run)
                if off <= JOIN_FT * ppf and JOIN_FT * ppf < t < length - JOIN_FT * ppf:
                    cuts.append(t)
        (x0, y0), (x1, y1) = run
        ts = [0.0] + sorted(cuts) + [length]
        for a, b in zip(ts, ts[1:]):
            if b - a > 0:
                out.append(((x0 + (x1 - x0) * a / length, y0 + (y1 - y0) * a / length),
                            (x0 + (x1 - x0) * b / length, y0 + (y1 - y0) * b / length)))
    return out


def is_cut(run: Seg, symbols: list[tuple[float, float]], ppf: float) -> bool:
    length = math.dist(*run)
    for s in symbols:
        t, off = _along(s, run)
        gap = max(0.0, -t, t - length)
        if math.hypot(gap, off) <= NEAR_FT * ppf:
            return True
    return False


def uncut(runs: list[Seg], symbols: list[tuple[float, float]], ppf: float) -> tuple[list[Seg], int]:
    """(the long runs no symbol cuts, how many long runs there are) — empty
    unless the plan cuts most of its walls and these are the odd ones out. Pure."""
    long_runs = [r for r in runs if math.dist(*r) >= MIN_RUN_FT * ppf]
    if len(long_runs) < MIN_RUNS or len(symbols) < MIN_SYMBOLS:
        return [], len(long_runs)
    missing = [r for r in long_runs if not is_cut(r, symbols, ppf)]
    if len(long_runs) - len(missing) < MIN_CUT_SHARE * len(long_runs):
        return [], len(long_runs)
    return missing, len(long_runs)


def typical_on_line(run: Seg, runs: list[Seg], typical: list[tuple[float, float]], ppf: float) -> bool:
    """Whether a section marked TYP cuts another piece of the same straight wall: 8238 S-101's
    "6/S-501 TYP" speaks for the wall on both sides of its door openings. Not across a wall that
    meets it (no gap), as in `split_at_joins`. Pure."""
    return any(
        other != run and _same_angle(_angle(run), _angle(other), 0.05)
        and max(_along(p, run)[1] for p in other) <= SAME_LINE_FT * ppf
        and JOIN_FT / 2 * ppf < min(math.dist(p, q) for p in run for q in other) <= OPENING_FT * ppf and is_cut(other, typical, ppf)
        for other in runs
    )


def render(page):
    """The page in grey at ZOOM, as a numpy array (display space)."""
    import numpy as np

    pix = page.get_pixmap(matrix=fitz.Matrix(ZOOM, ZOOM), colorspace=fitz.csGRAY)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w)


def read_runs(page, ppf: float, img=None) -> list[Seg]:
    """The page's wall runs, in DISPLAY space (the rendered picture's)."""
    import cv2
    import numpy as np

    img = render(page) if img is None else img
    dark = (img < 128).astype(np.uint8) * 255
    piece = int(MIN_PIECE_FT * ppf * ZOOM)
    found = cv2.HoughLinesP(dark, 1, np.pi / 720, threshold=int(piece * 0.8), minLineLength=piece, maxLineGap=1)
    lines = [] if found is None else [((x0 / ZOOM, y0 / ZOOM), (x1 / ZOOM, y1 / ZOOM)) for x0, y0, x1, y1 in found[:, 0]]

    def dark_inside(seg: Seg) -> bool:
        n, filled = 12, 0
        (x0, y0), (x1, y1) = seg
        for k in range(n):
            x = int((x0 + (x1 - x0) * (k + 0.5) / n) * ZOOM)
            y = int((y0 + (y1 - y0) * (k + 0.5) / n) * ZOOM)
            if 0 <= y < img.shape[0] and 0 <= x < img.shape[1] and img[y, x] < 128:
                filled += 1
        return filled > n / 2

    return split_at_joins(runs_of(wall_pieces(lines, ppf, dark_inside), ppf), ppf)


def _near_words(run: Seg, words: list[tuple], pattern: re.Pattern, reach_ft: float, ppf: float) -> list[tuple]:
    length = math.dist(*run)
    out = []
    for w in words:
        if not pattern.match(w[4].strip(".,;:")):
            continue
        t, off = _along(((w[0] + w[2]) / 2, (w[1] + w[3]) / 2), run)
        if -ppf <= t <= length + ppf and off <= reach_ft * ppf:
            out.append((off, w))
    return out


def _line_box(word: tuple, words: list[tuple]) -> tuple[float, float, float, float]:
    """The box of the text line a word sits on ("EXISTING CMU WALL")."""
    x0, y0, x1, y1 = word[:4]
    cy, height = (y0 + y1) / 2, y1 - y0
    grew = True
    while grew:
        grew = False
        for w in words:
            if abs((w[1] + w[3]) / 2 - cy) <= height / 2 and (0 <= w[0] - x1 <= height or 0 <= x0 - w[2] <= height):
                x0, x1, grew = min(x0, w[0]), max(x1, w[2]), True
    return x0, y0, x1, y1


def existing_ends(words: list[tuple], leaders: list[Seg]) -> list[tuple[float, float]]:
    """Where the leader lines that start at an EXISTING label end. Once a page, never once a
    wall run: State Center S101 (EXISTING on every note, a dense drawing) took minutes."""
    out = []
    for w in words:
        if not EXISTING.match(w[4].strip(".,;:")):
            continue
        x0, y0, x1, y1 = _line_box(w, words)
        for a, b in leaders:
            for start, end in ((a, b), (b, a)):
                if math.hypot(max(x0 - start[0], 0, start[0] - x1), max(y0 - start[1], 0, start[1] - y1)) <= LEADER_START_PT:
                    out.append(end)
    return out


def existing(run: Seg, words: list[tuple], ppf: float, ends: list[tuple[float, float]] = ()) -> bool:
    """An EXISTING label beside the run, or one whose leader line ends on it (`existing_ends`):
    not new work, so no section is owed."""
    if _near_words(run, words, EXISTING, EXISTING_FT, ppf):
        return True
    length = math.dist(*run)
    return any(-ppf <= t <= length + ppf and off <= 1.5 * ppf for t, off in (_along(e, run) for e in ends))


def table_row(run: Seg, words: list[tuple]) -> bool:
    """A schedule's ruled row, two long lines with its words centred between them
    (Madison 9289 S101's FOOTING SCHEDULE). Pure."""
    length = math.dist(*run)
    centred = near = 0
    for w in words:
        t, off = _along(((w[0] + w[2]) / 2, (w[1] + w[3]) / 2), run)
        if 0 <= t <= length:
            centred += off <= (w[3] - w[1]) / 4
            near += off <= 8 * (w[3] - w[1]) and w[4].strip(".,;:").upper() == "SCHEDULE"
    return bool(near) and centred >= 2


def off_plan(run: Seg, page_rect, titles: list[tuple]) -> bool:
    """The drawing's own frame, or a line of a section or elevation drawn on the plan's
    sheet (Gatesville SF-02: a basin's plan above its section). `titles` are
    `review_aids.detail_titles`. Pure."""
    import review_aids

    (x0, y0), (x1, y1) = run
    if abs(x1 - x0) >= FRAME_SHARE * page_rect.width or abs(y1 - y0) >= FRAME_SHARE * page_rect.height:
        return True
    for x, y in (run[0], ((x0 + x1) / 2, (y0 + y1) / 2), run[1]):
        title = review_aids.title_of(x, y, titles)
        if title and title[2].y0 >= y and _NOT_A_PLAN.search(title[1]) and not re.search(r"\bPLANS?\b", title[1], re.I):
            return True
    return False


def leader_lines(page) -> list[Seg]:
    """Every vector line and curve as (start, end) in DISPLAY space."""
    m = page.rotation_matrix
    out = []
    for d in page.get_drawings():
        for item in d["items"]:
            if item[0] in ("l", "c"):
                out.append((tuple(item[1] * m), tuple(item[-1] * m)))
    return out


def mark_on(run: Seg, words: list[tuple], ppf: float) -> str | None:
    """A footing/wall mark printed along the run ("W20"), if one is."""
    near = _near_words(run, words, MARK, 4.0, ppf)
    return min(near)[1][4] if near else None


def in_parts(words: list[tuple]) -> bool:
    """A floor drawn in areas over several sheets: a wall's section may be cut on the next one
    ("FOR CONTINUATION SEE SHEET S-113", Jennie Dean S-112). Pure."""
    text = " ".join(w[4].upper() for w in words)
    return bool(re.search(r"\b(?:CONTINUATION\W+SEE|MATCH\s?LINE)\b", text))


def on_page(page) -> tuple[list[tuple[Seg, str | None]], int, str | None]:
    """(uncut runs with their mark, how many long runs, note) for one plan."""
    import callouts
    import plan_match
    import review_aids

    scales = plan_match.page_scales(page)
    if not scales:
        return [], 0, "no drawing scale printed"
    ppf = min(scales)
    words = callouts.display_words(page)
    symbols = [(c["x"], c["y"]) for c in callouts.any_callouts(words)]
    if len(symbols) < MIN_SYMBOLS:
        return [], 0, None
    if in_parts(words):
        return [], 0, None
    ends = existing_ends(words, leader_lines(page))
    titles = review_aids.detail_titles(review_aids._display_lines(page))
    runs = [r for r in read_runs(page, ppf) if not existing(r, words, ppf, ends) and not table_row(r, words)
            and not off_plan(r, page.rect, titles)]
    missing, total = uncut(runs, symbols, ppf)
    typ = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in words if re.match(r"TYP(?:ICAL)?\b", w[4], re.I)]
    typical = [s for s in symbols if any(math.dist(s, t) <= TYP_PT for t in typ)]
    missing = [r for r in missing if not typical_on_line(r, runs, typical, ppf)]
    return [(r, mark_on(r, words, ppf)) for r in missing], total, None


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """wall_without_section findings: one per uncut run. (findings, notes)."""
    from rfi_checks import Finding, fingerprint, page_label
    import pier_caps
    import plan_match

    out, notes = [], []
    for row in pages:
        # "other": 9782's foundation plans read as no particular kind; the title decides.
        if row.sheet_kind not in (None, "plan", "other"):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None or not pier_caps.is_foundation(row.region_text, page):
            continue
        try:
            missing, total, note = on_page(page)
        except Exception as exc:  # a picture that will not render is a note, never a failed scan
            missing, total, note = [], 0, f"could not read the walls ({type(exc).__name__})"
        label = page_label(row)
        if note:
            notes.append(f"Wall sections on {label}: {note}")
        if not missing:
            continue
        ppf = min(plan_match.page_scales(page))
        pad = PAD_FT * ppf
        to_stored = page.derotation_matrix
        cut = total - len(missing)
        for run, mark in missing:
            r = fitz.Rect(fitz.Point(run[0]) * to_stored, fitz.Point(run[0]) * to_stored)
            r.include_point(fitz.Point(run[1]) * to_stored)
            length = round(math.dist(*run) / ppf)
            wall = f"the {mark} wall" if mark else "a foundation wall"
            mid = ((run[0][0] + run[1][0]) / 2, (run[0][1] + run[1][1]) / 2)
            out.append(Finding(
                check_type="wall_without_section",
                fingerprint=fingerprint("wall_without_section", row.document_id, str(row.page_number),
                                        f"{round(mid[0] / 20)}:{round(mid[1] / 20)}"),
                confidence="low",
                subject=f"No section cut through {wall} on {label}"[:120],
                question=(f"On {label}, sections are cut through {cut} of the plan's {total} foundation wall runs, but "
                          f"{wall} (about {length} ft long) has no section or detail symbol on it. Which section gives "
                          f"this wall's type, thickness and footing?"),
                evidence=[{
                    "documentId": row.document_id,
                    "pageNumber": row.page_number,
                    "combinedPageNumber": row.combined_page_number,
                    "sheetNumber": row.sheet_number,
                    "bbox": {"x": round(r.x0 - pad, 2), "y": round(r.y0 - pad, 2),
                             "width": round(r.width + 2 * pad, 2), "height": round(r.height + 2 * pad, 2)},
                    "chunkId": None,
                    "quote": f"{wall}, no section cut",
                    "role": "finding",
                }],
                facts={"sheet": row.sheet_number, "mark": mark, "lengthFt": length, "cutRuns": cut, "runs": total},
            ))
    return out, notes
