"""Two drilled-pier problems read off a foundation plan's drawing, no model.

Denver PD RFI 001 on S-101A:
  Q2  the pier at grid 3/D is drawn about 5" off grid D, and nothing dimensions
      it off the line (its other direction is dimensioned): `pier_off_grid`.
  Q3  the pier tagged 93'-3" (top of pier) sits under a grade beam whose note
      reads B/GB= 92'-6", so the pier top is 9" above the beam's bottom:
      `pier_above_grade_beam`.

A pier is a RING on the plan: a circle 1'-6" to 5'-0" across at the printed
scale, drawn as curves or as many short straight pieces (a dashed circle is
~40 of them). Each piece votes for the centre one radius away along its normal,
and a centre is kept when the pieces near that radius cover most of the circle.

pier_off_grid: a pier whose centre is OFF_MIN_IN..OFF_MAX_IN off the nearest grid
line of one direction looks like it belongs on that line and does not, so it
needs a dimension: any length written along that direction within NEAR_DIM_FT
counts as one, so the error falls toward silence. A pier further off is plainly
placed by something else (a wall corner, a core) and left alone.

pier_above_grade_beam: a box tag with a mark over an elevation (DP24B-8' over
93'-3") names the nearest pier's top. Where a "B/GB=" note's leader lands on that
pier, the sheet's own rule is that the pier top IS the beam's bottom (on S-101A
three of the four such piers agree exactly). A top that matches no beam landing
on it and stands above the lowest one is a pier poking into its beam.

Measured over the foundation plans of seven client sets (Denver S + A, UT Law S
+ A, Victaulic, and two more): each fires once, on the pier the RFI clouds.
"""

from __future__ import annotations

import math
import re
from collections import Counter

import fitz
import numpy as np

import page_memo

MIN_DIA_IN, MAX_DIA_IN, DIA_STEP_IN = 18, 60, 6
MIN_VOTES = 8
MIN_SECTORS = 9  # of 12 thirty-degree sectors
OFF_MIN_IN, OFF_MAX_IN = 3.0, 12.0
NEAR_DIM_FT = 9.0
TAG_MAX_FT = 8.0  # a pier tag sits this close to its pier
LANDING_FT = 1.5  # a beam note's leader dot this far outside the ring still lands on it
LEADER_REACH_PT = 14.0
LINE_REACH_PT = 60.0  # a grid line may stop this short of the pier
PAD_FT = 3.0
MAX_EVIDENCE = 5

# A short length a dimension string carries: 1'-6", 4 1/2", 8'-6 3/4". Feet under
# 50, so an elevation tag (93'-3") is not one.
_DIM = re.compile(r"^(?:([1-4]?\d)'\s*-?\s*)?(\d{1,2})(?:\s+\d/\d{1,2})?\"$")
_ELEV = re.compile(r"^(\d{1,4})'\s*-?\s*(\d{1,2})(?:\s+(\d{1,2})/(\d{1,2}))?\"$")
_BEAM_NOTE = re.compile(r"^(?:B/|B\.O\.|BOT(?:TOM)?\.?\s+(?:OF\s+)?)\s*(?:GB|G\.B\.|GRADE\s+BEAM)\s*=?\s*(.+)$", re.I)
_MARK = re.compile(r"^[A-Z]{1,4}\d")


def elevation_inches(text: str) -> float | None:
    """93'-3" → 1119.0; anything else None. Pure."""
    m = _ELEV.match(text.strip())
    if not m:
        return None
    v = int(m.group(1)) * 12 + int(m.group(2))
    return v + (int(m.group(3)) / int(m.group(4)) if m.group(3) and int(m.group(4)) else 0)


def fmt_inches(v: float) -> str:
    return f"{int(v // 12)}'-{v % 12:g}\""


def ring_centres(pieces: list[tuple[float, float, float, float]], radius: float) -> list[tuple[float, float, int]]:
    """(x, y, pieces) of every circle of `radius` the pieces draw. Pure: `pieces` are
    (mid x, mid y, unit dx, unit dy)."""
    votes = Counter()
    for x, y, ux, uy in pieces:
        for s in (1, -1):
            votes[(round(x - s * uy * radius), round(y + s * ux * radius))] += 1
    tol = max(0.8, 0.12 * radius)
    # Arrays, not a loop over every piece for every centre: 4 minutes a sheet on 8238 S-101 (33,000 pieces).
    xs_all, ys_all, ux_all, uy_all = np.array(pieces, dtype=float).reshape(-1, 4).T
    out = []
    for (cx, cy), n in votes.items():
        if n < MIN_VOTES:
            continue
        dx, dy = xs_all - cx, ys_all - cy
        band = np.abs(np.hypot(dx, dy) - radius) < tol
        # Most pieces there must run ALONG the circle: a hatch puts short lines at every radius, any
        # way round (a floor grating on Grand Island S202, gravel on State Center S101), and the sides of a
        # square run along it only at their middles.
        mask = band & (np.abs(dx * ux_all + dy * uy_all) < 0.25 * radius)
        if mask.sum() < 0.6 * band.sum():
            continue
        near = list(zip(xs_all[mask].tolist(), ys_all[mask].tolist()))
        sectors = {int(((math.degrees(math.atan2(y - cy, x - cx)) + 360) % 360) // 30) for x, y in near}
        if len(sectors) >= MIN_SECTORS:
            xs, ys = [p[0] for p in near], [p[1] for p in near]  # middle of the extremes: uneven coverage pulls a mean
            out.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, len(near)))
    return out


def _bezier(p0, p1, p2, p3, t):
    """(point, tangent) of a cubic at t."""
    u = 1 - t
    pt = [u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d for a, b, c, d in zip(p0, p1, p2, p3)]
    tg = [3 * u * u * (b - a) + 6 * u * t * (c - b) + 3 * t * t * (d - c) for a, b, c, d in zip(p0, p1, p2, p3)]
    return pt, tg


def _pieces(drawings, longest: float) -> list[tuple[float, float, float, float]]:
    """(mid x, mid y, unit dx, unit dy) of every short straight piece, and four samples
    along every curve (a circle drawn as four curves is otherwise four votes)."""
    out = []
    for d in drawings:
        for it in d["items"]:
            if it[0] == "l":
                (ax, ay), (bx, by) = it[1], it[2]
                length = math.hypot(bx - ax, by - ay)
                if 0.3 < length <= longest:
                    out.append(((ax + bx) / 2, (ay + by) / 2, (bx - ax) / length, (by - ay) / length))
            elif it[0] == "c" and math.dist(it[1], it[4]) <= 3 * longest:  # a quarter circle's chord is 2x a piece
                for t in (0.125, 0.375, 0.625, 0.875):
                    (x, y), (dx, dy) = _bezier(*it[1:5], t)
                    norm = math.hypot(dx, dy)
                    if norm > 0:
                        out.append((x, y, dx / norm, dy / norm))
    return out


def is_quadrant(rect, x: float, y: float, r: float) -> bool:
    """A filled quarter of the ring at (x, y): the target beside an elevation (VA Gainesville
    SB-101, "T/ PILE CAP EL. 83'-2 3/4\""), never a pier. Pure."""
    x0, y0, x1, y1 = rect
    return min(abs(x - x0), abs(x - x1)) < 0.15 * r and min(abs(y - y0), abs(y - y1)) < 0.15 * r \
        and all(0.7 * r < s < 1.2 * r for s in (x1 - x0, y1 - y0))


def pier_rings(page, ppf: float) -> list[tuple[float, float, float]]:
    """(x, y, diameter in inches) of every pier ring, in DISPLAY space."""
    return page_memo.memo(f"pier_rings@3:{ppf}", page, lambda: _pier_rings(page, ppf))  # two checks ask


def _pier_rings(page, ppf: float) -> list[tuple[float, float, float]]:
    found, drawings = [], page.get_cdrawings()
    for dia in range(MIN_DIA_IN, MAX_DIA_IN + 1, DIA_STEP_IN):
        r = dia / 24 * ppf
        found += [(x, y, dia, n) for x, y, n in ring_centres(_pieces(drawings, max(1.0, 0.7 * r)), r)]
    # A ring with a word inside is a section symbol or a grid bubble ("1" over "S2.206"), not a pier.
    words = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in page.get_text("words")]
    dark = [d["rect"] for d in drawings if d.get("fill") and max(d["fill"]) < 0.3]
    out: list[tuple[float, float, float, int]] = []
    for f in sorted(found, key=lambda f: -f[3]):  # one ring per place, the best-drawn size
        if any(is_quadrant(r, f[0], f[1], f[2] / 24 * ppf) for r in dark):
            continue
        inner = 0.8 * f[2] / 24 * ppf
        if all(math.hypot(f[0] - g[0], f[1] - g[1]) > 3 for g in out) \
                and not any(math.hypot(x - f[0], y - f[1]) < inner for x, y in words):
            out.append(f)
    m = page.rotation_matrix
    return [(*fitz.Point(x, y) * m, dia) for x, y, dia, _ in out]


def text_lines(page) -> list[tuple[str, fitz.Rect, str]]:
    """(text, display rect, 'h'|'v' writing direction) of every text line."""
    m = page.rotation_matrix
    linear = fitz.Matrix(m.a, m.b, m.c, m.d, 0, 0)
    out = []
    for b in page.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            text = " ".join(s["text"].strip() for s in line["spans"]).strip()
            if not text:
                continue
            dx, dy = fitz.Point(line["dir"]) * linear
            out.append((text, fitz.Rect(line["bbox"]) * m, "h" if abs(dx) >= abs(dy) else "v"))
    return out


def off_grid(at: tuple[float, float], ppf: float, columns: dict[str, float], rows: dict[str, float],
             lines: list[tuple[str, fitz.Rect, str]]) -> list[tuple[str, str, float]]:
    """(axis word, grid label, inches off) for each direction the pier sits a little off
    its nearest grid line with no length written along that direction nearby. Pure."""
    out = []
    for axis, lines_of, pos, run in (("column", columns, at[0], "h"), ("row", rows, at[1], "v")):
        if not lines_of:
            continue
        label = min(lines_of, key=lambda k: abs(lines_of[k] - pos))
        inches = abs(lines_of[label] - pos) / ppf * 12
        if not OFF_MIN_IN <= inches <= OFF_MAX_IN:
            continue
        reach = NEAR_DIM_FT * ppf
        if any(d == run and _DIM.match(t) and math.hypot((r.x0 + r.x1) / 2 - at[0], (r.y0 + r.y1) / 2 - at[1]) < reach
               for t, r, d in lines):
            continue
        out.append((axis, label, inches))
    return out


def line_beside(at: tuple[float, float], axis: str, pos: float, straight: dict) -> bool:
    """Whether the grid line is DRAWN straight at `pos` near the pier. On a building turned on the
    sheet the lines run at a slant, so where a bubble is printed says nothing about where its line
    is here (VA San Diego SF101B-C, "11\" off row line E.2"). `straight`: {axis: [(at, start, end)]}. Pure."""
    along = at[1] if axis == "column" else at[0]
    return any(abs(p - pos) <= 1.5 and a - LINE_REACH_PT <= along <= b + LINE_REACH_PT for p, a, b in straight[axis])


def straight_lines(page) -> dict:
    """The page's level and upright line pieces, as `line_beside` reads them. Display space."""
    m = page.rotation_matrix
    out = {"column": [], "row": []}
    for d in page.get_cdrawings():
        for it in d["items"]:
            if it[0] != "l":
                continue
            a, b = fitz.Point(it[1]) * m, fitz.Point(it[2]) * m
            if abs(a.x - b.x) < 0.3 and abs(a.y - b.y) > 4:
                out["column"].append((a.x, min(a.y, b.y), max(a.y, b.y)))
            elif abs(a.y - b.y) < 0.3 and abs(a.x - b.x) > 4:
                out["row"].append((a.y, min(a.x, b.x), max(a.x, b.x)))
    return out


def pier_tops(lines: list[tuple[str, fitz.Rect, str]]) -> list[tuple[str, float, fitz.Rect]]:
    """(mark, top elevation in inches, rect) of each box tag: a mark line directly over a
    bare elevation. Pure."""
    out = []
    for text, r, _ in lines:
        top = elevation_inches(text)
        if top is None:
            continue
        above = [(t, a) for t, a, _ in lines if a.y1 <= r.y0 + 1 and r.y0 - a.y1 < 8 and a.x0 < r.x1 and a.x1 > r.x0
                 and _MARK.match(t) and not _BEAM_NOTE.match(t)]
        if above:
            out.append((above[0][0], top, r | above[0][1]))
    return out


def beam_landings(page, lines) -> list[tuple[float, str, tuple[float, float]]]:
    """(bottom of grade beam in inches, note text, display point its leader dot lands on)."""
    m = page.rotation_matrix
    dots, segs = [], []
    for d in page.get_drawings():
        r = d["rect"]
        if d.get("fill") and 2 < r.width < 7 and abs(r.width - r.height) < 1 and any(i[0] == "c" for i in d["items"]):
            dots.append(fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2) * m)
        segs += [(it[1] * m, it[2] * m) for it in d["items"] if it[0] == "l"]
    out = []
    for text, r, _ in lines:
        note = _BEAM_NOTE.match(text)
        value = elevation_inches(note.group(1)) if note else None
        if value is None:
            continue
        for a, b in segs:
            for end, other in ((a, b), (b, a)):
                at_text = (r.x0 - LEADER_REACH_PT <= end.x <= r.x0 + 1 or r.x1 - 1 <= end.x <= r.x1 + LEADER_REACH_PT) \
                    and r.y0 - 3 <= end.y <= r.y1 + 3
                dot = next((p for p in dots if abs(p - other) < 1.5), None) if at_text else None
                if dot is not None:
                    out.append((value, text, (dot.x, dot.y)))
    return out


def above_beam(top: float, beams: list[float]) -> float | None:
    """The lowest beam bottom the pier top stands above, when the top matches none. Pure."""
    if not beams or top in beams or top <= min(beams):
        return None
    return min(beams)


def _evidence(row, page, at, ppf, quote) -> dict:
    """A box PAD_FT round a display-space point, stored unrotated like every evidence box."""
    p, pad = fitz.Point(at) * page.derotation_matrix, PAD_FT * ppf
    return {"documentId": row.document_id, "pageNumber": row.page_number,
            "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
            "bbox": {"x": round(p.x - pad, 2), "y": round(p.y - pad, 2), "width": round(2 * pad, 2),
                     "height": round(2 * pad, 2)},
            "chunkId": None, "quote": quote, "role": "finding"}


def _read(row, open_page):
    import grid
    import pier_caps
    import plan_match

    if row.sheet_kind not in (None, "plan"):
        return None
    page = open_page(row.document_id, row.page_number)
    if page is None or not pier_caps.is_foundation(row.region_text, page):
        return None
    scales = plan_match.page_scales(page)
    if not scales:
        return None
    ppf = min(scales)
    rings = pier_rings(page, ppf)
    if not rings:
        return None
    try:
        columns, rows = grid.page_grid(page)
    except Exception:  # noqa: BLE001 — no grid only costs the off-grid half
        columns, rows = {}, {}
    return page, ppf, rings, columns, rows, text_lines(page)


def findings(pages, chunks, open_page, kinds=("pier_off_grid", "pier_above_grade_beam")) -> tuple[list, list[str]]:
    """pier_off_grid and pier_above_grade_beam findings, those in `kinds`. (findings, notes)."""
    from rfi_checks import Finding, fingerprint, page_label
    import tag_lengths

    out = []
    for row in pages:
        read = _read(row, open_page)
        if read is None:
            continue
        page, ppf, rings, columns, rows, lines = read
        label = page_label(row)

        offs = [(ring, hit) for ring in rings for hit in off_grid(ring[:2], ppf, columns, rows, lines)] \
            if "pier_off_grid" in kinds else []
        if offs:
            straight = straight_lines(page)
            offs = [(ring, hit) for ring, hit in offs
                    if line_beside(ring[:2], hit[0], (columns if hit[0] == "column" else rows)[hit[1]], straight)]
        if offs:
            places = []
            for (x, y, dia), (axis, line, inches) in offs:
                where = tag_lengths.near_grid((x, y), columns, rows) or "the plan"
                places.append(f"the {dia}\" round pier or column near {where} is about {round(inches)}\" off {axis} line {line}")
            many = len(offs) > 1
            out.append(Finding(
                check_type="pier_off_grid",
                fingerprint=fingerprint("pier_off_grid", row.document_id, str(row.page_number),
                                        *sorted(f"{round(x / 10)}:{round(y / 10)}" for (x, y, _), _ in offs)),
                confidence="medium",
                subject=f"Pier{'s' if many else ''} drawn off the grid with no dimension on {label}"[:120],
                question=(f"On {label}, {'; '.join(places[:MAX_EVIDENCE])}, and no dimension locates "
                          f"{'them' if many else 'it'} off that line. Is {'each' if many else 'the'} pier centred on the "
                          f"grid line, or what is the offset?"),
                evidence=[_evidence(row, page, (x, y), ppf, "pier off grid") for (x, y, _), _ in offs[:MAX_EVIDENCE]],
                facts={"sheet": row.sheet_number, "count": len(offs)},
            ))

        landings = beam_landings(page, lines) if "pier_above_grade_beam" in kinds else []
        if not landings:
            continue
        hits = []
        for mark, top, r in pier_tops(lines):
            c = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
            ring = min(rings, key=lambda g: math.hypot(g[0] - c[0], g[1] - c[1]))
            if math.hypot(ring[0] - c[0], ring[1] - c[1]) > TAG_MAX_FT * ppf:
                continue
            reach = ring[2] / 24 * ppf + LANDING_FT * ppf
            beams = {v: t for v, t, p in landings if math.hypot(p[0] - ring[0], p[1] - ring[1]) < reach}
            low = above_beam(top, list(beams))
            if low is not None:
                hits.append((mark, top, low, beams[low], ring))
        if not hits:
            continue
        for mark, top, low, note, ring in hits:
            where = tag_lengths.near_grid(ring[:2], columns, rows)
            at = f" near grid {where}" if where else ""
            out.append(Finding(
                check_type="pier_above_grade_beam",
                fingerprint=fingerprint("pier_above_grade_beam", row.document_id, str(row.page_number), mark,
                                        fmt_inches(top), fmt_inches(low)),
                confidence="medium",
                subject=f"{mark} top {fmt_inches(top)} above grade beam bottom {fmt_inches(low)} on {label}"[:120],
                question=(f"On {label}, pier {mark}{at} is tagged with a top of {fmt_inches(top)}, but the grade beam "
                          f"over it is noted \"{note}\", so the pier top is "
                          f"{top - low:g}\" above the bottom of the beam. Which elevation governs the pier top?"),
                evidence=[_evidence(row, page, ring[:2], ppf, f"{mark} {fmt_inches(top)}; {note}")],
                facts={"sheet": row.sheet_number, "mark": mark, "top": fmt_inches(top), "beam": fmt_inches(low)},
            ))
    return out, []


class _Check:
    """One of the two checks, with the `findings` signature the scan and the review call."""

    def __init__(self, kind: str):
        self.kind = kind

    def findings(self, pages, chunks, open_page):
        return findings(pages, chunks, open_page, kinds=(self.kind,))


OFF_GRID = _Check("pier_off_grid")
ABOVE_BEAM = _Check("pier_above_grade_beam")
