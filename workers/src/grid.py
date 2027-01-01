"""Where a sheet's grid lines are, read from the PDF's own geometry.

This is not a guess and not a model's opinion. A grid bubble is a drawn circle
with exactly one grid-shaped word inside it, and its centre is a coordinate the
drawing itself carries. Everything that needs to talk about "grid 7/C" — the
eval generator deriving an answer, the vision pass deciding what to crop —
should be looking at the same bubbles, which is why this lives here rather than
in either caller.

It moved OUT of benchmarks/drawing_truth.py, and the move has a cost worth
stating plainly. While the generator was the only reader, the eval could
falsify anything the pipeline believed about the grid. Once the vision pass
reads the same module, a misdetected grid is wrong in BOTH places at once: the
crop labelled 4/B and the expected answer for 4/B would agree with each other
and disagree with the drawing, and no run would notice. The alternative —
detecting the grid twice, once per side — is worse, because this repo has
already paid for duplicated rules that drifted (the identifier regex, the
combined-numbering rule, the storage switch). One definition plus a stated
blind spot beats two definitions and a silent divergence. The blind spot is
covered by `drawing_truth.py --explain`, read by a person once per sheet.

The trap this encodes is the reason the whole file exists. Asked by hand for
the footing at grid 7/C, the answer given was F10 — measured against the
drawing frame's zone markers, the evenly spaced letters and numbers printed in
the border. The right answer is F12. Zone markers and grid bubbles are
indistinguishable in a text dump; only the geometry separates them, and only
the circle does it reliably.
"""

from __future__ import annotations

import math
import re

import fitz

# A grid bubble's circle, in points. Detail callouts share these dimensions —
# they are told apart by how many words sit inside, not by size.
BUBBLE_MIN_PT = 30.0
BUBBLE_MAX_PT = 45.0
BUBBLE_ASPECT = (0.85, 1.18)

# A grid label: "7", "4.6", "11.3", "B", "DD". A detail callout's second token
# ("S-301.0") fails this, and so does anything from the drawing body.
GRID_LABEL = re.compile(r"\d+(?:\.\d+)?|[A-Z]{1,2}")

# Bubbles are on an axis if their cross-coordinate agrees within this. Drawn
# grid lines are exact; the tolerance absorbs only the bubble's own centring.
AXIS_TOL_PT = 6.0

# An axis needs this many bubbles. Two points define a line through any pair of
# strays; three is the smallest number that has to be deliberate.
MIN_AXIS = 3


def centre(rect: fitz.Rect) -> tuple[float, float]:
    return ((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2)


# Bump with rfi_scan.GRID_CACHE_VERSION (a test holds them equal): a review
# shares styled_systems readings through Redis under this version.
STYLED_VERSION = 14


def bubbles(page: fitz.Page) -> list[tuple[str, float, float]]:
    """`_bubbles`, reused for a page a review already read (page_memo)."""
    import page_memo

    return page_memo.memo("bubbles@1", page, lambda: _bubbles(page))


def _bubbles(page: fitz.Page) -> list[tuple[str, float, float]]:
    """Circled grid labels, in the page's DISPLAYED coordinate space.

    Display space because that is where the user and the renderer both live;
    `get_text` and `get_drawings` report unrotated coordinates, so everything is
    mapped once, here, rather than at each comparison.
    """
    to_display = ~page.derotation_matrix
    words = page.get_text("words")
    out: list[tuple[str, float, float]] = []
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if rect.width <= 0 or rect.height <= 0:
            continue
        if not BUBBLE_MIN_PT < rect.width < BUBBLE_MAX_PT:
            continue
        if not BUBBLE_ASPECT[0] < rect.width / rect.height < BUBBLE_ASPECT[1]:
            continue
        if not any(item[0] == "c" for item in drawing["items"]):
            continue
        inside = [
            w
            for x0, y0, x1, y1, w, *_ in words
            if rect.x0 <= (x0 + x1) / 2 <= rect.x1 and rect.y0 <= (y0 + y1) / 2 <= rect.y1
        ]
        # Exactly one word: two means a detail callout ("6" + "S-301.0"), which
        # is a reference to another sheet and not a grid line at all.
        if len(inside) == 1 and GRID_LABEL.fullmatch(inside[0]):
            out.append((inside[0], *centre(rect * to_display)))
    return out


def axes(found: list[tuple[str, float, float]]) -> tuple[dict, dict]:
    """Split bubbles into the column grid (a shared y) and the row grid (a
    shared x). A sheet's angled wing has bubbles on neither and is skipped."""

    def cluster(index: int) -> list[list[tuple[str, float, float]]]:
        groups: list[list[tuple[str, float, float]]] = []
        for bubble in sorted(found, key=lambda b: b[index + 1]):
            value = bubble[index + 1]
            if groups and abs(groups[-1][-1][index + 1] - value) <= AXIS_TOL_PT:
                groups[-1].append(bubble)
            else:
                groups.append([bubble])
        return [g for g in groups if len(g) >= MIN_AXIS]

    # Columns share a y (index 1); rows share an x (index 0).
    col_groups = cluster(1)
    row_groups = cluster(0)
    columns = {b[0]: b[1] for g in col_groups for b in g}
    rows = {b[0]: b[2] for g in row_groups for b in g}
    return columns, rows


def transposed(columns: dict[str, float], rows: dict[str, float]) -> bool:
    """Whether the geometric axes carry each other's names.

    `bubbles` reports DISPLAY coordinates, so on a /Rotate 90 sheet the grid
    lines labelled 1, 2, 3 share a display x rather than a display y: geometry
    files the numbered axis as the rows and the lettered axis as the columns.
    The labels are never wrong, only the two axis NAMES swap, which is why a
    generated case survived it — it asked about "column line B" and derived the
    answer at the same point, self-consistently.

    It stops being survivable in Phase B. A crop's label is handed to the model
    as the one thing it does NOT have to work out, so "B/2" for an intersection
    the drawing calls 2/B is a wrong answer supplied by us, agreed on by both
    readers of this module at once, and invisible to every check — precisely
    the failure the docstring above warns that sharing makes possible.

    Geometry cannot break this tie, so the CONVENTION does: column lines are
    numbered, row lines are lettered. It fires only when that is unambiguous —
    every label on one axis numeric and every label on the other alphabetic —
    and otherwise nothing is reordered. A sheet that letters its columns would
    be read backwards; a rotated sheet is the far commoner case (it is the
    whole reason `region.py` exists), and `--crops` prints the labels for a
    person to check once per sheet.
    """
    if not columns or not rows:
        return False
    return all(label[:1].isalpha() for label in columns) and all(
        label[:1].isdigit() for label in rows
    )


def intersections(
    columns: dict[str, float], rows: dict[str, float]
) -> list[tuple[str, str, float, float]]:
    """Every (column, row) crossing, as (column label, row label, x, y).

    The one place that decides what "4/B" MEANS in points. Both readers ask
    here: the generator turns it into an expected answer, the vision pass turns
    it into a crop. Written twice they could disagree about the same name, and
    the disagreement would be invisible — the crop labelled 4/B and the truth
    for 4/B would each be internally consistent.

    Sorted by label so a dump is diffable between runs.

    `columns` holds an x per label and `rows` a y — DIFFERENT coordinates, which
    is why a sheet whose axes are transposed (see `transposed`) cannot be fixed
    by swapping the two dicts. There the numbered lines each sit at a constant
    y and the lettered ones at a constant x, so the point is assembled the
    other way round. Getting this wrong does not mislabel an intersection, it
    reflects the whole grid about its diagonal.
    """
    if transposed(columns, rows):
        return [
            (col, row, rx, cy)
            for col, cy in sorted(rows.items())
            for row, rx in sorted(columns.items())
        ]
    return [
        (col, row, cx, cy)
        for col, cx in sorted(columns.items())
        for row, cy in sorted(rows.items())
    ]


def spacing(values: list[float]) -> float:
    """The typical gap between adjacent grid lines on one axis — the "bay".

    MEDIAN, not minimum. A bay is the natural unit for sizing a crop, and the
    tempting definition is the smallest gap, which is what `drawing_eval.mjs`
    uses to annotate drift. It is wrong here: this sheet's columns are 130 to
    218pt apart, and sizing every crop off the 130 would cut the furthest
    footing label (83.7pt from its intersection) out of the crop that is
    supposed to contain it. The minimum is the right unit for "is this label
    one bay away"; the median is the right unit for "how much drawing belongs
    to one intersection".

    0.0 when an axis has fewer than two lines, which is a sheet this module
    should not be cropping at all.
    """
    ordered = sorted(values)
    gaps = [b - a for a, b in zip(ordered, ordered[1:])]
    if not gaps:
        return 0.0
    gaps.sort()
    middle = len(gaps) // 2
    return gaps[middle] if len(gaps) % 2 else (gaps[middle - 1] + gaps[middle]) / 2


# --- Every grid on a sheet, by drawing style ----------------------------------
#
# `bubbles` answers "where is THIS sheet's grid" for the vision pass and the
# eval, and its size window was set on one ARCH E1 sheet. The RFI grid check
# asks a different question — "do two grids disagree about a line's name" —
# and needs two things `bubbles` deliberately throws away.
#
# Size. The 36x24 structural sheet that motivated this draws its bubbles at
# 27pt and its architectural companion at 18pt. Both fall under BUBBLE_MIN_PT,
# so `bubbles` sees no grid at all on that set. The window here is wide; what
# keeps it honest is the axis rule (three bubbles on one line) and the
# comparison that follows.
#
# Style. A sheet can carry two grids — its own, and another discipline's drawn
# in as a background — on the SAME lines with DIFFERENT labels. Pooled into one
# axis, `axes` keys by label and cannot tell them apart. Grouped by (size,
# colour) first, each becomes its own system. Callers strip annotations first
# (`without_markup`): a grid pasted on as markup is not one the drawing has.

STYLED_MIN_PT = 12.0
STYLED_MAX_PT = 48.0
# Words on a sheet shaped like a grid label. A page with fewer cannot hold a
# grid on two axes, and skipping its vector scan is most of the cost saved on
# a set that is mostly details and schedules.
MIN_GRID_WORDS = 6
SIZE_TOL_PT = 2.0
# Wider than GRID_LABEL by one shape: a secondary line between two lettered
# ones ("C.1", "F.7", "B1.5"). `bubbles` refuses those on purpose — its callers
# ask about intersections of primary lines — but a secondary line sitting
# where the other drawing puts a primary one is exactly a naming mismatch.
# A letter-and-number name is a line too: Leland South Congress names its main
# lines A1 .. A8 and B1 .. B7 (secondaries A4.4, B1.5) against AA .. BK — the
# old pattern took "A4.4" and refused "A2", so every main line was dropped.
# A star marks a second building's lines (9086 names one building's 1* .. 10* and
# A* .. D*, the other's 3 .. 13 and A .. G): it is part of the name, 1* is not 1.
STYLED_LABEL = re.compile(r"(?:\d+(?:\.\d+)?|[A-Z]{1,2}\d*(?:\.\d+)?)\*?")


def _colour_name(rgb) -> str:
    if not rgb:
        return "black"
    r, g, b = (float(v) for v in rgb[:3])
    if max(r, g, b) - min(r, g, b) < 0.12:
        if max(r, g, b) < 0.25:
            return "black"
        return "grey"
    if b > r and b > g:
        return "blue"
    if r > g and r > b:
        return "red" if g < 0.5 else "orange"
    if g > r and g > b:
        return "green"
    return "coloured"


def without_markup(page: fitz.Page) -> fitz.Page:
    """The page with every annotation removed — IN MEMORY, on the caller's copy.

    PyMuPDF reads annotation appearances as though they were drawn on the
    sheet: `get_text` returns a FreeText note's words and `get_cdrawings` a
    stamp's circles. That is how a client's RFI markup became part of a grid:
    the structural sheet it came back on carried a pasted "Snapshot" stamp of
    the ARCHITECTURAL grid bubbles beside the structural ones, and the check
    compared the two as though the engineer had drawn both. A finding has to
    come from the drawings as issued, not from someone's markup of them —
    otherwise a marked-up set and a clean one give different answers, and the
    marked one answers questions the reviewer has already asked.

    Only for a document opened from a temporary download: this mutates the
    in-memory document, and saving it would strip the file.
    """
    # Re-read the first annotation each time: deleting a note also deletes its
    # replies (Bluebeam/Acrobat comment threads), so a list made up front holds
    # replies that are already gone ("Annot is not bound to a page").
    while (annot := page.first_annot) is not None:
        page.delete_annot(annot)
    return page


# --- Leaders: a bubble printed away from its line ---------------------------

# A leader endpoint touches the bubble within this of its circle, and two
# leader pieces join within LEADER_JOIN_PT.
LEADER_TOUCH_PT = 2.0
LEADER_JOIN_PT = 0.75
# A leader moves a bubble at most this many bubble diameters off its line.
LEADER_MAX_DIAMETERS = 2.0
LEADER_OFF_CENTRE = 0.15


def _segments(page: fitz.Page, to_display) -> list[tuple[float, float, float, float]]:
    """Every straight line piece on the page, in display space."""
    out = []
    for drawing in page.get_cdrawings():
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            a, b = fitz.Point(item[1]) * to_display, fitz.Point(item[2]) * to_display
            out.append((a.x, a.y, b.x, b.y))
    return out


def _ends_index(segments) -> dict[tuple[int, int], list[int]]:
    """Which lines end in each LEADER_JOIN_PT cell. Built once a page: a dense sheet
    has a hundred thousand lines, and reading them all again for every bend, then
    for every bubble, took minutes (9782 S101A, then its plumbing sheets)."""
    ends: dict[tuple[int, int], list[int]] = {}
    for i, t in enumerate(segments):
        for x, y in {(t[0], t[1]), (t[2], t[3])}:
            ends.setdefault((int(x // LEADER_JOIN_PT), int(y // LEADER_JOIN_PT)), []).append(i)
    return ends


def leader_target(bubble: fitz.Rect, segments: list[tuple[float, float, float, float]],
                  ends: dict | None = None) -> tuple[float | None, float | None]:
    """Where a bubble's KINKED leader lands: (x of the line it runs to, or None;
    y of the line it runs to, or None). Pure, on display-space segments.

    Only the drafter's leader SHAPE counts: a straight stub out of the bubble,
    one diagonal, then a piece PARALLEL to the stub running on toward the
    drawing. Anything looser walks into whatever line happens to touch a
    crowded bubble — the first version snapped half of A3.01's bubbles onto
    the sheet border and hid the client's real RFI 002. The bubble then moves
    only ACROSS the stub (a vertical stub moves x, never y), by at most
    LEADER_MAX_DIAMETERS bubble widths.
    """
    cx, cy = (bubble.x0 + bubble.x1) / 2, (bubble.y0 + bubble.y1) / 2
    radius = bubble.width / 2

    def dist(pt) -> float:
        return ((pt[0] - cx) ** 2 + (pt[1] - cy) ** 2) ** 0.5

    def vertical(t) -> bool:
        return abs(t[2] - t[0]) <= 0.5 and abs(t[3] - t[1]) > 1

    def horizontal(t) -> bool:
        return abs(t[3] - t[1]) <= 0.5 and abs(t[2] - t[0]) > 1

    def joined(here, t):
        """The far end of `t` when one of its ends is at `here`, else None."""
        if abs(t[0] - here[0]) + abs(t[1] - here[1]) <= LEADER_JOIN_PT:
            return (t[2], t[3])
        if abs(t[2] - here[0]) + abs(t[3] - here[1]) <= LEADER_JOIN_PT:
            return (t[0], t[1])
        return None

    ends = _ends_index(segments) if ends is None else ends

    def within(x0, y0, x1, y1):
        """The lines with an end in these cells, in drawing order."""
        cells = ((i, j) for i in range(int(x0 // LEADER_JOIN_PT) - 1, int(x1 // LEADER_JOIN_PT) + 2)
                 for j in range(int(y0 // LEADER_JOIN_PT) - 1, int(y1 // LEADER_JOIN_PT) + 2))
        return [segments[k] for k in sorted({k for c in cells for k in ends.get(c, ())})]

    def touching(here):
        return within(*here, *here)

    def carries_on(stub, start, end) -> bool:
        """The stub's own line runs on straight past its end (dashes included):
        it is the grid line itself, met by a dimension line (Ops S-sheet "BL"
        with an 8" dimension 5pt under the bubble), and not a leader."""
        axis = 1 if vertical(stub) else 0
        across = 1 - axis
        ahead = 1 if end[axis] > start[axis] else -1
        for t in segments:
            if t is stub or not (vertical(t) if axis == 1 else horizontal(t)):
                continue
            if abs(t[across] - stub[across]) > 0.5:
                continue
            near = min((t[axis], t[axis + 2]), key=lambda v: abs(v - end[axis]))
            if 0 <= (near - end[axis]) * ahead <= bubble.width:
                return True
        return False

    # The drafter's diagonal first; a square jog only when no diagonal leader
    # exists, so a bubble the diagonal rule already placed never moves.
    reach = radius + LEADER_TOUCH_PT
    stubs = within(cx - reach, cy - reach, cx + reach, cy + reach)
    for allow_jog in (False, True):
        for stub in stubs:
            if not (vertical(stub) or horizontal(stub)):
                continue
            # A leader points at the bubble's centre; a wall's edge under a bubble does not (Cooper ISD A200.1's D9).
            if abs(stub[0] - cx if vertical(stub) else stub[1] - cy) > LEADER_OFF_CENTRE * bubble.width:
                continue
            for start, end in (((stub[0], stub[1]), (stub[2], stub[3])), ((stub[2], stub[3]), (stub[0], stub[1]))):
                if abs(dist(start) - radius) > LEADER_TOUCH_PT or dist(end) <= dist(start) + 1:
                    continue
                # The middle piece may also be a square JOG across the stub (8027 S102
                # bubble A: stub right, drop, line on), but only off a stub shorter
                # than the bubble: a grid line's own solid run ends where a
                # dimension line crosses it, and that crossing is not a leader.
                short = dist(end) - radius <= bubble.width
                diagonals = [(t, joined(end, t)) for t in touching(end) if t is not stub]
                for diag, bend in diagonals:
                    # A leader leads AWAY; the white mask behind a label (its box and one
                    # diagonal, 7952 PA-100.5's bubble 10) turns back.
                    if bend is None or dist(bend) <= dist(end):
                        continue
                    jog = (allow_jog and short and (vertical(diag) if horizontal(stub) else horizontal(diag))
                           and not carries_on(stub, start, end))
                    if (vertical(diag) or horizontal(diag)) and not jog:
                        continue
                    for last in touching(bend):
                        if last is stub or last is diag:
                            continue
                        tip = joined(bend, last)
                        if tip is None:
                            continue
                        if vertical(stub) and vertical(last) and (tip[1] - bend[1]) * (end[1] - start[1]) > 0:
                            x = last[0]
                            if abs(x - cx) <= LEADER_MAX_DIAMETERS * bubble.width:
                                return x, None
                        if horizontal(stub) and horizontal(last) and (tip[0] - bend[0]) * (end[0] - start[0]) > 0:
                            y = last[1]
                            if abs(y - cy) <= LEADER_MAX_DIAMETERS * bubble.width:
                                return None, y
    return None, None


def _line_at(label: str, printed: float, found, on_line, index: int) -> float:
    """The line position for the bubble `axes` placed at `printed`."""
    for other, x, y, _ in found:
        if other == label and (x, y)[index] == printed:
            return on_line.get((label, x, y), (x, y))[index]
    return printed


def _on_line(shown: fitz.Rect, x: float, y: float, segments, ends) -> tuple[float, float]:
    lx, ly = leader_target(shown, segments, ends)
    return (x if lx is None else lx), (y if ly is None else ly)


# A bubble drawn as a RING OF SHORT STRAIGHT PIECES rather than a curve. A
# client set (a hangar, 103 sheets) draws every grid bubble as 24 separate
# 3.5pt line segments about 13pt from the label, over a white square mask —
# no "c" item anywhere — so styled_systems found a grid on 6 of 103 sheets and
# the full scan could line up nothing. A ring is recognised only around ONE
# grid label, at one radius within RING_RADIUS_TOL, covering at least
# RING_MIN_BINS of 12 angular sectors: a hatch or a dimension tick does not
# surround a lone letter evenly.
RING_SEGMENT_MAX_PT = 8.0
RING_MIN_SEGMENTS = 12
RING_MIN_BINS = 10
RING_RADIUS_TOL = 2.5


def _short_segments(page: fitz.Page) -> list[tuple[float, float, str, float]]:
    """(mid x, mid y, colour, length) of every short straight piece on the
    page, in unrotated space — what a ring bubble is made of."""
    out = []
    for drawing in page.get_cdrawings():
        colour = _colour_name(drawing.get("color") or drawing.get("fill"))
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            (ax, ay), (bx, by) = item[1], item[2]
            length = math.hypot(bx - ax, by - ay)
            if 0.3 < length < RING_SEGMENT_MAX_PT:
                out.append(((ax + bx) / 2, (ay + by) / 2, colour, length))
    return out


def ring_around(cx: float, cy: float, mids: list[tuple]) -> tuple[float, float, float, str] | None:
    """(centre x, centre y, radius, colour) of a ring of short pieces around
    a label at (cx, cy), or None. Pure: `mids` are (x, y, colour, length).

    A ring is a drawn bubble only when it is CLEAN: one radius (every piece
    within RING_RADIUS_TOL of it, measured from the ring's own centre), pieces
    of one length, the label at its centre, and nothing drawn inside it. The
    first version asked only for pieces at one distance all the way round, and
    on an electrical plan the light fixtures, switches and wiring around room
    tags passed at radii of 1 to 20pt."""
    near = sorted(
        (math.hypot(m[0] - cx, m[1] - cy), m) for m in mids
        if STYLED_MIN_PT / 2 <= math.hypot(m[0] - cx, m[1] - cy) <= STYLED_MAX_PT / 2
    )
    best = None
    for i in range(len(near)):
        group = [m for d, m in near[i:] if d - near[i][0] <= 2 * RING_RADIUS_TOL]
        if len(group) < RING_MIN_SEGMENTS:
            continue
        ox = sum(m[0] for m in group) / len(group)
        oy = sum(m[1] for m in group) / len(group)
        dists = [math.hypot(m[0] - ox, m[1] - oy) for m in group]
        radius = sum(dists) / len(dists)
        if not STYLED_MIN_PT / 2 <= radius <= STYLED_MAX_PT / 2:
            continue
        if max(abs(d - radius) for d in dists) > RING_RADIUS_TOL:
            continue
        if math.hypot(ox - cx, oy - cy) > max(3.0, 0.4 * radius):
            continue
        lengths = [m[3] for m in group]
        if max(lengths) > 1.6 * min(lengths):
            continue
        bins = {int(((math.degrees(math.atan2(m[1] - oy, m[0] - ox)) + 360) % 360) // 30) for m in group}
        if len(bins) < RING_MIN_BINS:
            continue
        if sum(1 for m in mids if math.hypot(m[0] - ox, m[1] - oy) < 0.6 * radius) > 2:
            continue  # a bubble is empty inside but for its label, which is text
        if best is None or len(group) > best[0]:
            colours = [m[2] for m in group]
            best = (len(group), ox, oy, radius, max(set(colours), key=colours.count))
    return None if best is None else best[1:]


def _ring_bubbles(page: fitz.Page, words) -> list[tuple[str, fitz.Rect, str]]:
    """(label, unrotated rect, colour) for each grid label inside a segment ring."""
    labels = [w for w in words if STYLED_LABEL.fullmatch(w[4])]
    if not labels:
        return []
    cell = STYLED_MAX_PT
    buckets: dict[tuple[int, int], list] = {}
    for mid in _short_segments(page):
        buckets.setdefault((int(mid[0] // cell), int(mid[1] // cell)), []).append(mid)
    if not buckets:
        return []
    out = []
    for w in labels:
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        gx, gy = int(cx // cell), int(cy // cell)
        mids = [m for dx in (-1, 0, 1) for dy in (-1, 0, 1) for m in buckets.get((gx + dx, gy + dy), ())]
        ring = ring_around(cx, cy, mids)
        if ring is None:
            continue
        ox, oy, r, colour = ring
        rect = fitz.Rect(ox - r, oy - r, ox + r, oy + r)
        inside = [v for v in words if rect.x0 <= (v[0] + v[2]) / 2 <= rect.x1 and rect.y0 <= (v[1] + v[3]) / 2 <= rect.y1]
        if len(inside) == 1:
            out.append((w[4], rect, colour))
    return out


# A bubble drawn as a DIAMOND: 9086's structural plans (S100-S102) and its starred
# grid are four 45-degree strokes, each its own drawing, so there is no curve to see.
DIAMOND_TOL_PT = 1.0
# How far a grid line runs from its diamond, in diamond widths. Over 15 sets the grids run
# 7 to 45 and a wall tag's leader 0.8 to 1.6 (V, W, X in a row, tagging three walls).
DIAMOND_LINE_WIDTHS = 3.0


def _line_runs(bubble: fitz.Rect, vertical_row: bool, segments) -> bool:
    """Whether a straight line, solid or dashed, runs from this bubble at right
    angles to its row for DIAMOND_LINE_WIDTHS bubble widths. Pure."""
    along, across = (0, 1) if vertical_row else (1, 0)
    c, size = centre(bubble), bubble.width
    pieces = [(t[along] - c[along], t[along + 2] - c[along]) for t in segments
              if abs(t[across] - c[across]) <= 0.6 and abs(t[across + 2] - c[across]) <= 0.6]
    for way in (1, -1):
        end = size / 2
        for near, far in sorted((min(a * way, b * way), max(a * way, b * way)) for a, b in pieces):
            if near <= end + size:  # a dash's gap, or a dimension line's tick
                end = max(end, far)
        if end >= size * (0.5 + DIAMOND_LINE_WIDTHS):
            return True
    return False


def _diamond_bubbles(page: fitz.Page, words, drawings, to_display) -> list[tuple[str, fitz.Rect, str]]:
    """(label, unrotated rect, colour) for each grid label alone in a diamond.

    Keynotes and window tags are diamonds too, so a diamond counts only in a row
    (`bubble_rows`) whose names run in order, at least half with a long line leaving
    ACROSS it (`_line_runs`).
    """
    labels = [w for w in words if STYLED_LABEL.fullmatch(w[4])]
    # Each 45-degree stroke is a side of the diamond left or right of it: file it under both centres.
    sides: dict[tuple[int, int], list[tuple[float, float, float, tuple[bool, bool], str]]] = {}
    for drawing in drawings:
        colour = None
        for item in drawing["items"]:
            if item[0] == "l":
                strokes = [(item[1], item[2])]
            elif item[0] == "qu":
                ul, ur, ll, lr = item[1]
                strokes = [(ul, ur), (ur, lr), (lr, ll), (ll, ul)]
            else:
                continue
            for (ax, ay), (bx, by) in strokes:
                half = abs(ax - bx)
                if not STYLED_MIN_PT / 2 < half < STYLED_MAX_PT / 2 or abs(half - abs(ay - by)) > DIAMOND_TOL_PT:
                    continue
                colour = colour or _colour_name(drawing.get("color") or drawing.get("fill"))
                for cx, cy in ((ax, by), (bx, ay)):
                    quadrant = ((ax + bx) / 2 > cx, (ay + by) / 2 > cy)
                    sides.setdefault((int(cx // STYLED_MAX_PT), int(cy // STYLED_MAX_PT)), []).append(
                        (cx, cy, half, quadrant, colour))
    found: list[tuple[str, fitz.Rect, str]] = []
    for w in labels:
        x, y = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        gx, gy = int(x // STYLED_MAX_PT), int(y // STYLED_MAX_PT)
        near = [s for i in (-1, 0, 1) for j in (-1, 0, 1) for s in sides.get((gx + i, gy + j), ())
                if abs(s[0] - x) + abs(s[1] - y) < s[2] / 2]
        for cx, cy, half, _, colour in near:
            if len({s[3] for s in near if max(abs(s[0] - cx), abs(s[1] - cy), abs(s[2] - half)) <= DIAMOND_TOL_PT}) < 4:
                continue
            inside = [v for v in words if abs((v[0] + v[2]) / 2 - cx) + abs((v[1] + v[3]) / 2 - cy) < half]
            if len(inside) == 1:
                found.append((w[4], fitz.Rect(cx - half, cy - half, cx + half, cy + half), colour))
                break
    if len(found) < BUBBLE_ROW_MIN:
        return []
    segments = _segments(page, to_display)
    shown = [fitz.Rect(rect * to_display).normalize() for _, rect, _ in found]
    name = {tuple(r): f[0] for f, r in zip(found, shown)}
    kept = set()
    for vertical, row in bubble_rows(shown):
        row = [tuple(r) for r in sorted(row, key=lambda r: r.y0 if vertical else r.x0)]
        # Two plans stacked on one sheet repeat the names along one row (S100): each run is its own grid end.
        runs: list[list[tuple]] = [[]]
        for r in row:
            if name[r] in {name[o] for o in runs[-1]}:
                runs.append([])
            runs[-1].append(r)
        for run in runs:
            if (len(run) >= MIN_AXIS and in_order([name[r].rstrip("*") for r in run])
                    and sum(_line_runs(fitz.Rect(r), vertical, segments) for r in run) * 2 >= len(run)):
                kept.update(run)
    return [f for f, r in zip(found, shown) if tuple(r) in kept]


def styled_systems(page: fitz.Page) -> list[dict]:
    """`_styled_systems`, reused for a page already read — by this worker or,
    through Redis, any other (page_memo). Untagged pages are read every time."""
    import page_memo

    found = page_memo.memo(f"styled_systems@{STYLED_VERSION}", page, lambda: _styled_systems(page), shared=True)
    if found or not drawn_text(page):
        return found
    import ocr

    # Memoised only where OCR can run: a worker without it must not pin "no grid" for one that has it.
    if not ocr.available("rfi"):
        return []
    return page_memo.memo(f"ocr_systems@{OCR_GRID_VERSION}", page, lambda: ocr_systems(page), shared=True)


def _styled_systems(page: fitz.Page) -> list[dict]:
    """Every grid on the page, one per bubble STYLE, in display coordinates.

    Each is {"style": "blue 27pt", "along_x": {label: x}, "along_y": {label: y},
    "bubbles": {label: [[x0, y0, x1, y1], ...]}}. `along_x` holds lines whose bubbles
    share a y — their position is an x — and `along_y` the other way round.
    Deliberately NOT called columns and rows: which is which is a convention
    (`transposed`), and comparing two grids only needs the geometry.
    """
    words = page.get_text("words")
    if sum(1 for w in words if STYLED_LABEL.fullmatch(w[4])) < MIN_GRID_WORDS:
        return []
    drawings = page.get_cdrawings()
    to_display = ~page.derotation_matrix
    by_colour = _bubbles_by_colour(page, words, drawings)
    if any(by_colour.values()):
        for label, rect, colour in _building_line_boxes(words, drawings):
            shown = rect * to_display
            by_colour.setdefault(colour, []).append((label, *centre(shown), shown, rect.width))

    return _systems_from(page, by_colour)


def _bubbles_by_colour(page: fitz.Page, words, drawings) -> dict[str, list[tuple[str, float, float, fitz.Rect, float]]]:
    """Every labelled bubble on the page, curve, ring or diamond, lined up with another or not."""
    to_display = ~page.derotation_matrix
    by_colour: dict[str, list[tuple[str, float, float, fitz.Rect, float]]] = {}
    for drawing in drawings:
        rect = fitz.Rect(drawing["rect"])
        if rect.width <= 0 or rect.height <= 0:
            continue
        if not STYLED_MIN_PT < rect.width < STYLED_MAX_PT:
            continue
        if not BUBBLE_ASPECT[0] < rect.width / rect.height < BUBBLE_ASPECT[1]:
            continue
        if not any(item[0] == "c" for item in drawing["items"]):
            continue
        inside = [
            w[4]
            for w in words
            if rect.x0 <= (w[0] + w[2]) / 2 <= rect.x1 and rect.y0 <= (w[1] + w[3]) / 2 <= rect.y1
        ]
        if len(inside) != 1 or not STYLED_LABEL.fullmatch(inside[0]):
            continue
        colour = _colour_name(drawing.get("color") or drawing.get("fill"))
        shown = rect * to_display
        by_colour.setdefault(colour, []).append((inside[0], *centre(shown), shown, rect.width))
    if not any(by_colour.values()):
        # Only when no curve bubble exists: a set draws its bubbles one way.
        for label, rect, colour in _ring_bubbles(page, words):
            shown = rect * to_display
            by_colour.setdefault(colour, []).append((label, *centre(shown), shown, rect.width))
    for label, rect, colour in _diamond_bubbles(page, words, drawings, to_display):
        shown = rect * to_display
        by_colour.setdefault(f"{colour} diamond", []).append((label, *centre(shown), shown, rect.width))
    return by_colour


def single_bubbles(page: fitz.Page) -> list[tuple[str, float, float]]:
    """(label, display x, display y) of every bubble, a lone one of a small view included,
    where its leader lands when it is pushed off its line."""
    found = [b for rows in _bubbles_by_colour(page, page.get_text("words"), page.get_cdrawings()).values() for b in rows]
    segments = _segments(page, ~page.derotation_matrix) if found else []
    ends = _ends_index(segments)
    lines = ((label, *_on_line(shown, x, y, segments, ends)) for label, x, y, shown, _ in found)
    return sorted({(label, round(x, 1), round(y, 1)) for label, x, y in lines})


# A building line ("BL-1", "BL-A") bubbled in a ROUNDED BOX at the end of a grid
# line. 9782 Parks: A101 numbers the lines between BL-1 and BL-11 as 2 .. 10 and
# S200 as 1 .. 9; on an even grid both namings line up equally well, and only the
# building lines, named alike on both, say which is right.
BUILDING_LINE = re.compile(r"BL-[A-Z0-9]{1,3}")


def _building_line_boxes(words, drawings) -> list[tuple[str, fitz.Rect, str]]:
    """(label, unrotated rect, colour) for each building-line label inside a box
    of bubble size. The box may be drawn in pieces (corner curves + sides), so it
    is the union of every small drawing lying wholly within a bubble's reach of
    the label — unless one drawing alone encloses it; it must enclose that label
    and no other word."""
    found = []
    half = STYLED_MAX_PT / 2
    for w in words:
        if not BUILDING_LINE.fullmatch(w[4]):
            continue
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        reach = fitz.Rect(cx - half, cy - half, cx + half, cy + half)
        parts = [d for d in drawings if (r := fitz.Rect(d["rect"])).width + r.height > 0 and reach.contains(r)]
        if not parts:
            continue
        label = fitz.Rect(w[:4])
        whole = [fitz.Rect(d["rect"]) for d in parts if fitz.Rect(d["rect"]).contains(label)]
        if whole:  # one drawing is the box; a stub of the grid line beside it is not part of it
            box = min(whole, key=lambda r: r.width * r.height)
        else:
            box = fitz.Rect(parts[0]["rect"])
            for d in parts[1:]:
                box |= fitz.Rect(d["rect"])
        if not (box.contains(label)  # first: a box that holds the label has a height to divide by
                and STYLED_MIN_PT < box.width < STYLED_MAX_PT
                and BUBBLE_ASPECT[0] < box.width / box.height < BUBBLE_ASPECT[1]):
            continue
        if sum(1 for o in words if box.contains(fitz.Point((o[0] + o[2]) / 2, (o[1] + o[3]) / 2))) != 1:
            continue
        # The OUTLINE's colour: S200 fills its box white and strokes it in separate black pieces.
        stroked = [d["color"] for d in parts if d.get("color")]
        colour = max(stroked, key=stroked.count) if stroked else parts[0].get("fill")
        found.append((w[4], box, _colour_name(colour)))
    return found


def _systems_from(page: fitz.Page, by_colour: dict[str, list[tuple[str, float, float, fitz.Rect, float]]],
                  ocr: bool = False) -> list[dict]:
    """Grid systems from labelled bubbles found by colour: (label, display x,
    display y, display rect, size). `ocr` marks systems whose labels were read
    by OCR (`ocr_systems`), so a finding built on them is capped like any
    other OCR finding."""
    to_display = ~page.derotation_matrix
    # A crowded grid end pushes its bubbles sideways on a kinked LEADER, so the
    # bubble no longer sits on its line. Read at the bubble, S2.106's G.9 and H
    # were 18pt (2 ft at 1/8") off the lines A3.25 draws them on, and the grid
    # check reported "G.9 = H" — a naming dispute the drawings do not have.
    # The bubbles are still GROUPED by where they are printed (a row of
    # bubbles shares a printed y however far each leader bends); only the
    # position reported for a line moves to where its leader lands. Grouped by
    # the corrected positions instead, A3.01's dense secondary lines chained
    # into false axes and hid the client's real RFI 002.
    on_line: dict[tuple[str, float, float], tuple[float, float]] = {}
    if any(by_colour.values()):
        segments = _segments(page, to_display)
        ends = _ends_index(segments)
        for found in by_colour.values():
            for label, x, y, shown, _ in found:
                on_line[(label, x, y)] = _on_line(shown, x, y, segments, ends)

    # Sizes are CLUSTERED per colour, never bucketed: one drafter's bubble is
    # one size give or take the stroke (26.9 beside 27.0), and a fixed bucket
    # edge between those splits one grid into two systems. Two grids a drafter
    # meant to tell apart differ by far more than SIZE_TOL_PT.
    groups: dict[str, list[tuple[str, float, float, fitz.Rect]]] = {}
    for colour, found in by_colour.items():
        found.sort(key=lambda item: item[4])
        clusters: list[list] = []
        for item in found:
            if clusters and item[4] - clusters[-1][-1][4] <= SIZE_TOL_PT:
                clusters[-1].append(item)
            else:
                clusters.append([item])
        for cluster in clusters:
            size = sorted(item[4] for item in cluster)[len(cluster) // 2]
            groups[f"{colour} {round(size)}pt"] = [item[:4] for item in cluster]

    systems = []
    for style, found in sorted(groups.items()):
        along_x, along_y = axes([(label, x, y) for label, x, y, _ in found])
        if not along_x and not along_y:
            continue
        along_x = {label: _line_at(label, at, found, on_line, 0) for label, at in along_x.items()}
        along_y = {label: _line_at(label, at, found, on_line, 1) for label, at in along_y.items()}
        # Every bubble of a label, not their union: a grid line is bubbled at
        # BOTH ends, and one box around both is a highlight the width of the
        # sheet. The caller picks one end.
        boxes: dict[str, list[list[float]]] = {}
        for label, _, _, shown in found:
            if label in along_x or label in along_y:
                boxes.setdefault(label, []).append([shown.x0, shown.y0, shown.x1, shown.y1])
        system = {"style": style, "along_x": along_x, "along_y": along_y, "bubbles": boxes}
        if ocr:
            system["ocr"] = True
        systems.append(system)
    return systems


def page_grid(page: fitz.Page) -> tuple[dict[str, float], dict[str, float]]:
    """THE sheet's grid, as (columns {label: x}, rows {label: y}). See
    `page_grid_with_bubbles`, which also says where each label is printed."""
    columns, rows, _ = page_grid_with_bubbles(page)
    return columns, rows


def page_grid_with_bubbles(
    page: fitz.Page,
) -> tuple[dict[str, float], dict[str, float], dict[str, list[tuple[float, float]]]]:
    """THE sheet's grid, as (columns {label: x}, rows {label: y}) — the one
    definition the vision pass crops from and the eval generator derives from.

    Read with the styled reader rather than `bubbles`, because `bubbles` is
    blind on most of the sets this product is actually given: its 30-45pt
    window was set on one ARCH E1 sheet, and a client's 36x24 structural set
    draws its bubbles at 27pt — `VLM_CROP=intersections` found no grid on it,
    logged that at INFO, and ran the whole-sheet pass on every page. It also
    refused secondary lines (`C.1`, `B1.6`), so a column on one had no crop.

    When a sheet carries more than one grid style (its own grid plus another
    discipline's drawn in as a background), the one with the most
    intersections is taken, whole, rather than pooling them: pooled, `axes`
    keys by label and two grids naming different lines "6" collapse into one
    line at whichever position was read last. A sheet whose bubbles differ in
    style between its two axes has no single style with both, and falls back
    to the pooled `bubbles` reading it always had.

    The third value is the display-space centre of every bubble of each label
    (a line is usually bubbled at both ends), which `one_name_per_crossing`
    needs and the axes alone cannot carry.
    """
    systems = [s for s in styled_systems(page) if s["along_x"] and s["along_y"]]
    if systems:
        best = max(
            systems,
            key=lambda s: (len(s["along_x"]) * len(s["along_y"]), s["style"]),
        )
        # Building lines name the cross-sheet comparison only (rfi_grid): here a
        # "BL-1" among numbers would stop `transposed` and every crossing reader.
        keep = lambda axis: {k: v for k, v in axis.items() if not BUILDING_LINE.fullmatch(k)}  # noqa: E731
        centres = {
            label: [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in boxes]
            for label, boxes in best["bubbles"].items() if not BUILDING_LINE.fullmatch(label)
        }
        return keep(best["along_x"]), keep(best["along_y"]), centres
    found = bubbles(page)
    columns, rows = axes(found)
    centres: dict[str, list[tuple[float, float]]] = {}
    for label, x, y in found:
        if label in columns or label in rows:
            centres.setdefault(label, []).append((x, y))
    return columns, rows, centres


# Two labels on one axis this close are ONE drawn line, not two.
COINCIDENT_PT = 2.0


def shared_lines(axis: dict[str, float]) -> list[list[str]]:
    """Groups of labels on one axis that sit at the same position.

    The client's S2.105 bubbles one horizontal line "2.3" at its left end and
    "2.4" at its right end (and "1.4"/"1.5" likewise); the line is drawn in
    two halves with a gap in the middle. Read as two lines, every crossing on
    it exists twice at one point, so a mark printed there is exactly as near
    one name as the other and was reported as BETWEEN them — 13 of that
    sheet's 29 "between" marks.
    """
    ordered = sorted(axis.items(), key=lambda kv: kv[1])
    groups: list[list[tuple[str, float]]] = []
    for label, at in ordered:
        if groups and at - groups[-1][-1][1] <= COINCIDENT_PT:
            groups[-1].append((label, at))
        else:
            groups.append([(label, at)])
    return [[label for label, _ in g] for g in groups if len(g) > 1]


def one_name_per_crossing(
    pairs: list[tuple[str, str, float, float]],
    shared: list[list[str]],
    centres: dict[str, list[tuple[float, float]]],
) -> list[tuple[str, str, float, float]]:
    """`pairs` with each point named once: where a line carries two names, a
    crossing takes the name whose bubble is NEARER to it.

    That is the drafter's own reading — the bubble at the left end names the
    left half — and it is the only one the geometry supports. It says nothing
    about whether two names for one line is intended; a caller that shows the
    result should say the line has two names. A label with no bubble recorded
    never wins a tie it is part of.
    """
    alias = {label: tuple(group) for group in shared for label in group}
    if not alias:
        return list(pairs)

    def reach(label: str, x: float, y: float) -> float:
        points = centres.get(label) or []
        return min(((px - x) ** 2 + (py - y) ** 2 for px, py in points), default=float("inf"))

    best: dict[tuple, tuple[float, int]] = {}
    for i, (col, row, x, y) in enumerate(pairs):
        key = (alias.get(col, (col,)), alias.get(row, (row,)))
        cost = (reach(col, x, y) if col in alias else 0.0) + (reach(row, x, y) if row in alias else 0.0)
        if key not in best or cost < best[key][0]:
            best[key] = (cost, i)
    keep = {i for _, i in best.values()}
    return [pair for i, pair in enumerate(pairs) if i in keep]


def is_secondary(label: str) -> bool:
    """A line between two others: `4.6`, `C.1`, `B1.5` — anything with a point.

    Real grid lines, and on a dense set most of them: the client's structural
    sheet carries 8 lettered and 6 numbered primary lines (48 intersections)
    and 360 once every secondary is counted.
    """
    return "." in label


def orientation(pairs) -> list[str]:
    """Which way each named set of grid lines runs on the sheet as displayed,
    in positional order. Empty when the geometry cannot say (one line only).

    `pairs` is `intersections(...)`. "Column lines" there is a naming
    CONVENTION (`transposed`: numbered = column), not the geometry — on the
    client's S2.105 the numbered lines run horizontally, and a chat told only
    "column lines: 1…6" called them vertical. This states what the viewer
    shows, from display coordinates, for every reader that names a grid."""
    xs: dict[str, list[float]] = {}
    ys: dict[str, list[float]] = {}
    for col, _, x, y in pairs:
        xs.setdefault(col, []).append(x)
        ys.setdefault(col, []).append(y)
    spread_x = max((max(v) - min(v) for v in xs.values() if len(v) > 1), default=0.0)
    spread_y = max((max(v) - min(v) for v in ys.values() if len(v) > 1), default=0.0)
    if spread_x == spread_y:
        return []
    # A column line whose crossings spread along x is drawn horizontally.
    columns_horizontal = spread_x > spread_y
    col_at = {c: (sum(ys[c]) if columns_horizontal else sum(xs[c])) / len(xs[c]) for c in xs}
    row_at: dict[str, list[float]] = {}
    for _, row, x, y in pairs:
        row_at.setdefault(row, []).append(x if columns_horizontal else y)
    cols_ordered = sorted(col_at, key=col_at.get)
    rows_ordered = sorted(row_at, key=lambda r: sum(row_at[r]) / len(row_at[r]))
    vertical, horizontal = (rows_ordered, cols_ordered) if columns_horizontal else (
        cols_ordered,
        rows_ordered,
    )
    v_name, h_name = ("row", "column") if columns_horizontal else ("column", "row")
    return [
        f"Drawn vertically on the sheet, left to right: {', '.join(vertical)} (the {v_name} lines).",
        f"Drawn horizontally on the sheet, top to bottom: {', '.join(horizontal)} (the {h_name} lines).",
    ]


# --- Grids whose labels are drawn as lines -------------------------------------

BUBBLE_ROW_TOL_PT = 3.0  # centres this close share a row of bubbles
BUBBLE_ROW_MIN = 3
OCR_GRID_VERSION = 1
# More bubbles than this in rows is not a grid (a fixture or symbol pattern), and each costs OCR calls.
OCR_GRID_MAX_BUBBLES = 80
OCR_GRID_PX = 300  # a bubble rendered this wide: its label reads at about 120px high
OCR_GRID_INNER = 0.8  # the disk kept inside a bubble: the ring itself clipped "16.5" to "6.5"


def drawn_text(page: fitz.Page) -> bool:
    """Whether a sheet's words are drawn as lines (no text layer to read grid
    labels from): the page_ocr thresholds for "text drawn as shapes"."""
    import config

    return (len(page.get_text("words")) <= config.OCR_SHAPE_TEXT_MAX_WORDS
            and len(page.get_cdrawings()) >= config.OCR_SHAPE_TEXT_MIN_DRAWINGS)


def drawn_circles(page: fitz.Page) -> list[fitz.Rect]:
    """Every closed path drawn as a circle of grid-bubble size, in UNROTATED
    space, label or not. A bezier's control points overshoot its arc, so each
    curve is sampled at its ends and middle: Victaulic S1.1G draws a bubble as
    two half-circle curves joined by short lines, 36x36 round but 36x47 by its
    control points."""
    out = []
    for d in page.get_drawings():
        pts = []
        for item in d["items"]:
            if item[0] == "c":
                p0, p1, p2, p3 = item[1:5]
                pts += [p0, fitz.Point((p0.x + 3 * p1.x + 3 * p2.x + p3.x) / 8, (p0.y + 3 * p1.y + 3 * p2.y + p3.y) / 8), p3]
            elif item[0] == "l":
                pts += [item[1], item[2]]
            else:
                pts = []
                break
        if sum(1 for item in d["items"] if item[0] == "c") < 2 or not pts or abs(pts[0] - pts[-1]) > 1.0:
            continue
        r = fitz.Rect(min(q.x for q in pts), min(q.y for q in pts), max(q.x for q in pts), max(q.y for q in pts))
        if STYLED_MIN_PT < r.width < STYLED_MAX_PT and BUBBLE_ASPECT[0] < r.width / max(r.height, 0.1) < BUBBLE_ASPECT[1]:
            out.append(r)
    return out


def bubble_rows(circles: list[fitz.Rect]) -> list[tuple[bool, list[fitz.Rect]]]:
    """(vertical?, circles) for every row of BUBBLE_ROW_MIN or more circles of
    one size whose centres share an x (a vertical row, at a sheet's side) or a
    y (a horizontal row). Pure."""
    rows = []
    for vertical in (True, False):
        key = (lambda r: (r.x0 + r.x1) / 2) if vertical else (lambda r: (r.y0 + r.y1) / 2)
        group: list[fitz.Rect] = []
        for r in sorted(circles, key=key) + [None]:
            if r is not None and group and abs(key(r) - key(group[0])) <= BUBBLE_ROW_TOL_PT \
                    and abs(r.width - group[0].width) <= 0.15 * group[0].width:
                group.append(r)
                continue
            if len(group) >= BUBBLE_ROW_MIN:
                rows.append((vertical, group))
            group = [r] if r is not None else []
    return rows


def label_from_reading(texts: list[str], copies: int = 1) -> str | None:
    """The grid label OCR read, or None. Pure. One copy must read as exactly one
    label; `copies` side by side (a lone letter the detector skips alone) must
    read as one label repeated, so "EEE" is E and "BE" is nothing."""
    # One copy read in pieces ("16 5") is a missed decimal point, never grid 165.
    if copies == 1 and (len(texts) != 1 or re.search(r"\s", texts[0].strip())):
        return None
    text = re.sub(r"\s+", "", "".join(texts)).upper()
    if not text:
        return None
    for n in ((1,) if copies == 1 else range(copies, 1, -1)):
        if len(text) % n == 0:
            label = text[: len(text) // n]
            if label * n == text and STYLED_LABEL.fullmatch(label):
                return label
    return None


def in_order(labels: list[str]) -> bool:
    """Whether labels in position order run one way: every number, or every
    letter-led label, strictly rising or strictly falling. Pure. A misread
    ("5.6" between 15 and 16) breaks the run, and the whole row is then not
    trusted rather than guessed at."""
    def key(label):
        m = re.fullmatch(r"([A-Z]{0,2})\.?(\d+(?:\.\d+)?)?", label)
        return (m.group(1), float(m.group(2) or 0)) if m else None
    keys = [key(x) for x in labels]
    if None in keys or len({bool(k[0]) for k in keys}) > 1:
        return False
    pairs = list(zip(keys, keys[1:]))
    return all(a < b for a, b in pairs) or all(a > b for a, b in pairs)


def _ocr_label(page: fitz.Page, shown: fitz.Rect) -> str | None:
    """The label inside one bubble (DISPLAY rect), read by OCR: the ring erased,
    the disk set on white, read once, then three copies side by side."""
    import numpy as np

    import ocr

    zoom = OCR_GRID_PX / shown.width
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=shown, alpha=False)
    disk = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy()
    h, w = disk.shape[:2]
    yy, xx = np.mgrid[:h, :w]
    disk[(yy - h / 2) ** 2 + (xx - w / 2) ** 2 > (min(h, w) / 2 * OCR_GRID_INNER) ** 2] = 255
    for copies in (1, 3):
        canvas = np.full((h * 3, w * (copies + 3), 3), 255, dtype=np.uint8)
        for k in range(copies):
            x = w + int(k * 0.6 * w)
            canvas[h:2 * h, x:x + w] = np.minimum(canvas[h:2 * h, x:x + w], disk)
        image = fitz.Pixmap(fitz.csRGB, canvas.shape[1], canvas.shape[0], canvas.tobytes(), False)
        label = label_from_reading([t for _, t, conf in ocr.image_lines(image, stage="rfi") if conf >= 0.5], copies)
        if label:
            return label
    return None


def _line_leaves(bubble: fitz.Rect, vertical_row: bool, segments) -> bool:
    """Whether a straight line leaves this bubble at right angles to its row:
    a grid line runs across the drawing from its bubble, while a detail
    title's circle carries only its underline, which runs ALONG the row. Pure."""
    cx, cy = centre(bubble)
    size = bubble.width
    for x0, y0, x1, y1 in segments:
        across = abs(y1 - y0) <= 1.0 if vertical_row else abs(x1 - x0) <= 1.0
        if not across or math.hypot(x1 - x0, y1 - y0) < 0.4 * size:
            continue
        if any(0.35 * size <= math.hypot(x - cx, y - cy) <= 1.0 * size for x, y in ((x0, y0), (x1, y1))):
            return True
    return False


def ocr_systems(page: fitz.Page) -> list[dict]:
    """Grid systems of a sheet whose labels are drawn as lines: the bubbles in
    rows (`bubble_rows`), each label read by OCR, a row kept only when its
    labels run in order (`in_order`). Lines whose label does not read are left
    out, never named from their neighbours. Victaulic's structural sheets
    (S1.1C, S1.1D, S1.1G) have no text layer, so no grid check could see them."""
    to_display = page.rotation_matrix
    rows = bubble_rows([fitz.Rect(r * to_display).normalize() for r in drawn_circles(page)])
    if not rows or sum(len(row) for _, row in rows) > OCR_GRID_MAX_BUBBLES:
        return []
    segments = _segments(page, to_display)
    found = []
    for vertical, row in rows:
        if sum(_line_leaves(r, vertical, segments) for r in row) * 2 < len(row):
            continue  # a row of detail-title circles, not grid bubbles (Victaulic S3.4's 4, 5, 6, 7)
        read = [(r, _ocr_label(page, r)) for r in sorted(row, key=lambda r: (r.y0, r.x0) if vertical else (r.x0, r.y0))]
        read = [(r, label) for r, label in read if label]
        if len(read) < 2 or not in_order([label for _, label in read]):
            continue
        found += [(label, *centre(r), r, r.width) for r, label in read]
    return _systems_from(page, {"ocr": found}, ocr=True) if found else []
