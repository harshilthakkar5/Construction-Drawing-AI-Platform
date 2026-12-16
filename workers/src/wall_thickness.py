"""Does a plan dimension its walls' thickness? Read off the drawing, no model.

9502 (Madison Warner Park) review: detail 1/S800 prints the frost wall's
thickness as "SEE PLAN", and the AI kept "S200 labels walls only by footing
marks and prints no wall thickness" — while S200 draws a short dimension across
the wall at W28 (1'-4") and W90 (1'-8"). A claim that a plan gives no wall
thickness is answered when the plan dimensions its walls like that.

A wall run is read as section_cuts reads it (two long parallel lines, light
between), its drawn thickness as wall_materials measures it (line centre to line
centre), and a dimension is one text line that is a single length of
MIN_IN..MAX_IN. The run is dimensioned when such a length, within SAME_IN of the
drawn thickness, sits beside it (REACH_FT off its centre line and at most
REACH_PT on paper, within its length). A plan dimensions its walls when at
least MIN_DIMENSIONED runs, and MIN_SHARE of the runs measured, are dimensioned:
one 8" string beside an 8" wall is a coincidence, a habit is not.
"""

from __future__ import annotations

import math

import fitz

REACH_FT = 3.0
REACH_PT = 40.0  # on paper too: at 1" = 1'-0" three feet is a third of the sheet
SAME_IN = 2.0
MIN_IN, MAX_IN = 4.0, 36.0
MIN_DIMENSIONED = 3
MIN_SHARE = 0.33  # 9502 S200: 10 of 23; no other A/S plan in five bid sets above 23%


def lengths(page) -> list[tuple[float, float, float]]:
    """(x, y, inches) in DISPLAY space for every text line that is one short length."""
    from rfi_review import parse_length

    m = page.rotation_matrix
    lines: dict[tuple, list] = {}
    for w in page.get_text("words"):
        lines.setdefault((w[5], w[6]), []).append(w)
    out = []
    for ws in lines.values():
        v = parse_length(" ".join(w[4] for w in ws))
        if v is not None and MIN_IN <= v <= MAX_IN:
            r = fitz.Rect(min(w[0] for w in ws), min(w[1] for w in ws),
                          max(w[2] for w in ws), max(w[3] for w in ws)) * m
            out.append(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, v))
    return out


def dimensioned(walls: list[tuple], dims: list[tuple[float, float, float]], ppf: float) -> int:
    """How many walls ((run, drawn inches)) carry a matching thickness string beside them. Pure."""
    from section_cuts import _along

    count = 0
    for run, inches in walls:
        length = math.dist(*run)
        reach = min(REACH_FT * ppf, REACH_PT)
        if any(0 <= t <= length and off <= reach and abs(v - inches) <= SAME_IN
               for x, y, v in dims for t, off in [_along((x, y), run)]):
            count += 1
    return count


def dimensions_walls(measured: int, hits: int) -> bool:
    """A plan that dimensions its walls as a habit. Pure."""
    return hits >= MIN_DIMENSIONED and hits >= MIN_SHARE * measured


def read(page) -> tuple[int, int] | None:
    """(walls measured, walls dimensioned) on one page, or None with no printed scale."""
    import plan_match
    import section_cuts as sc
    import wall_materials as wm

    scales = plan_match.page_scales(page)
    if not scales:
        return None
    ppf = min(scales)
    img = sc.render(page)
    walls = [(r, i) for r in sc.read_runs(page, ppf, img) if (i := wm.drawn_inches(img, r, ppf)) is not None]
    return len(walls), dimensioned(walls, lengths(page), ppf)
