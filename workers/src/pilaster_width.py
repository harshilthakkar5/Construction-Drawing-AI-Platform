"""A pilaster drawn on the plan wider or narrower than its own detail — read off
the PDFs, no model.

Denver PD RFI 002 Q3: on S-101B the pilaster at grid 4/D is drawn 3'-0" wide,
and the symbol beside it ("TYP", 6/S-323) sends the reader to a detail whose
TYPICAL PILASTER view dimensions it 1'-3" + 1'-3" = 2'-6". The team asked which
width governs.

Plan side: a pilaster is a dashed outline (short straight pieces, two or more
each way) 1'-0"–6'-0" across at the printed scale, standing on a wall that runs
on past BOTH of its sides (at a wall corner the corner pilaster has its own,
non-typical view). The one a detail symbol marks is the outline nearest it,
within NEAR_FT, and nearer than any other by a clear margin.

Detail side: on the symbol's target sheet, the detail's cell is found from its
big number (a Revit title row "6 | 3/4" = 1'-0" | GRADE BEAM PILASTERS", or the
SCALE-line titles `review_aids.detail_titles` reads). Inside it, only a view
titled TYPICAL … PILASTER counts — corner, end, section and "AT" views are
particular cases — and its width is the one row of lengths drawn along the
view's wall above that title (1'-3" + 1'-3"). A view with two rows that
disagree, or none, says nothing.

Over 654 pages (Denver S + A, UT Law S + A, Victaulic) it fires once, on
the RFI's pilaster (measured before it shipped).
"""

from __future__ import annotations

import math
import re

import fitz

NEAR_FT = 8.0       # a detail symbol sits this close to the outline it marks
MARGIN = 1.3        # the marked outline must be this much nearer than the next
MIN_FT, MAX_FT = 1.0, 6.0
WALL_PAST_FT = 1.0  # the wall runs on at least this far past each side of a typical pilaster
MIN_DIFF_IN = 3.0
MIN_WIDTH_IN = 12.0  # a row of lengths summing to less is cover or a bar spacing ("3" TYP")
TITLE_REACH_PT = 260.0
PAD_FT = 3.0

ELEMENT = re.compile(r"\bPILASTERS?\b", re.I)
# "TYPICAL PILASTER", "TYP. GRADE BEAM PILASTERS" — a view title, never a note ("PILASTER REINF").
TYPICAL_TITLE = re.compile(r"^TYP(?:ICAL|\.)?\s+(?:[A-Z]+\s+){0,3}PILASTERS?$", re.I)
# Any view title naming the element: what a row of lengths above it belongs to. Notes
# ("PILASTER REINF", "OF PILASTER WITH (3)") are not titles.
VIEW_TITLE = re.compile(r"^(?:[A-Z]+\s+){1,3}PILASTERS?(?:\s+(?:AT|SECTION|ELEVATION)\b.*)?$|^PILASTERS?\s+(?:SECTION|ELEVATION)\b.*$", re.I)
PARTICULAR = re.compile(r"\b(?:CORNER|END|SECTION|ELEVATION|AT)\b", re.I)


def _display_lines(page) -> list[tuple[str, fitz.Rect, bool, float]]:
    """(text, display rect, runs vertically, font size) per text line."""
    m = page.rotation_matrix
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = " ".join(s["text"] for s in line["spans"]).strip()
            if not text:
                continue
            dx, dy = line["dir"]
            vx, vy = dx * m.a + dy * m.c, dx * m.b + dy * m.d  # a direction turns, it does not move
            size = max(s["size"] for s in line["spans"])
            out.append((text, fitz.Rect(line["bbox"]) * m, abs(vy) > abs(vx), size))
    return out


def _segments(page) -> list[tuple[str, float, float, float, float]]:
    """Axis-aligned stroked/filled edges in DISPLAY space: (axis, at, start, end, width)."""
    m = page.rotation_matrix
    out = []
    for d in page.get_drawings():
        w = d.get("width") or 0.0
        for it in d["items"]:
            if it[0] == "l":
                ends = [(it[1] * m, it[2] * m)]
            elif it[0] == "re":
                r = fitz.Rect(it[1]) * m
                ends = [(r.tl, r.tr), (r.bl, r.br), (r.tl, r.bl), (r.tr, r.br)]
            else:
                continue
            for a, b in ends:
                if abs(a.y - b.y) < 0.05:
                    out.append(("h", a.y, min(a.x, b.x), max(a.x, b.x), w))
                elif abs(a.x - b.x) < 0.05:
                    out.append(("v", a.x, min(a.y, b.y), max(a.y, b.y), w))
    return out


def outlines(segs, ppf: float) -> list[fitz.Rect]:
    """Dashed rectangular outlines 1'-0"–6'-0" across: short pieces of one line
    weight chained end to end (a dash gap or a corner), two or more each way. Pure."""
    dash = [s for s in segs if 2.0 <= s[3] - s[2] <= 10.0 and s[4] > 0]
    ends = []
    for i, (axis, at, s, e, _) in enumerate(dash):
        pts = [(s, at), (e, at)] if axis == "h" else [(at, s), (at, e)]
        ends += [(i, p) for p in pts]
    parent = list(range(len(dash)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    cells: dict[tuple[int, int], list] = {}
    for i, p in ends:
        cells.setdefault((int(p[0] // 6), int(p[1] // 6)), []).append((i, p))
    for i, p in ends:
        cx, cy = int(p[0] // 6), int(p[1] // 6)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j, q in cells.get((cx + dx, cy + dy), []):
                    if j != i and round(dash[j][4], 2) == round(dash[i][4], 2) and math.dist(p, q) <= 5.0:
                        parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(dash)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for g in groups.values():
        hs = [dash[i] for i in g if dash[i][0] == "h"]
        vs = [dash[i] for i in g if dash[i][0] == "v"]
        if len(hs) < 2 or len(vs) < 2:
            continue
        x0 = min([s[2] for s in hs] + [s[1] for s in vs])
        x1 = max([s[3] for s in hs] + [s[1] for s in vs])
        y0 = min([s[1] for s in hs] + [s[2] for s in vs])
        y1 = max([s[1] for s in hs] + [s[3] for s in vs])
        r = fitz.Rect(x0, y0, x1, y1)
        if MIN_FT * ppf <= max(r.width, r.height) <= MAX_FT * ppf and min(r.width, r.height) >= 0.5 * ppf:
            out.append(r)
    return out


def along_wall(box: fitz.Rect, segs, ppf: float) -> str | None:
    """'h' or 'v': the axis of a wall running through `box` and on past both of
    its sides by WALL_PAST_FT; None at a corner or with no wall. Pure."""
    past = WALL_PAST_FT * ppf
    found = []
    for axis, lo, hi, a0, a1 in (("h", box.y0, box.y1, box.x0, box.x1), ("v", box.x0, box.x1, box.y0, box.y1)):
        inside = [s for s in segs if s[0] == axis and lo + 0.5 < s[1] < hi - 0.5 and s[3] - s[2] >= 2 * ppf]
        if any(s[2] <= a0 - past and s[3] > a0 for s in inside) and any(s[3] >= a1 + past and s[2] < a1 for s in inside):
            found.append(axis)
    return found[0] if len(found) == 1 else None


def marked(at: tuple[float, float], boxes: list[fitz.Rect], ppf: float) -> fitz.Rect | None:
    """The outline a symbol at `at` marks: the nearest within NEAR_FT, clearly nearer than the next. Pure."""
    near = sorted((math.dist(at, ((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)), i) for i, b in enumerate(boxes))
    if not near or near[0][0] > NEAR_FT * ppf:
        return None
    if len(near) > 1 and near[1][0] < MARGIN * near[0][0]:
        return None
    return boxes[near[0][1]]


def _numbers(lines) -> list[tuple[str, fitz.Rect]]:
    """The sheet's detail numbers: digits printed at the sheet's largest number size."""
    nums = [(t, r, s) for t, r, v, s in lines if not v and re.fullmatch(r"\d{1,2}", t)]
    if not nums:
        return []
    big = max(s for *_, s in nums)
    return [(t, r) for t, r, s in nums if s >= 0.8 * big]


def cell(number: str, lines, page_rect: fitz.Rect) -> fitz.Rect | None:
    """The area of detail `number`: above its title row, up to the title row of
    the detail above, across to the next detail number on its row. Pure over lines."""
    nums = _numbers(lines)
    mine = [r for t, r in nums if t == number]
    if len(mine) != 1:
        return None
    r = mine[0]
    right = min((o.x0 for _, o in nums if o.x0 > r.x1 and abs(o.y0 - r.y0) < 40), default=page_rect.x1) - 5
    top = max((o.y1 for _, o in nums if o.y1 < r.y0 - 40 and o.x0 < right and o.x0 >= r.x0 - 40), default=page_rect.y0) + 5
    return fitz.Rect(r.x0 - 20, top, right, r.y1 + 10)


def _rows(lines, area: fitz.Rect, vertical: bool) -> list[tuple[float, fitz.Rect, list[str]]]:
    """Rows of printed lengths in `area` running one way: (sum in inches, box, texts). Pure."""
    import rfi_review

    lengths = [(rfi_review.parse_length(t), r, t) for t, r, v, _ in lines if v == vertical and area.contains(r)]
    lengths = [x for x in lengths if x[0] is not None and x[0] > 0]
    # A row of horizontal dimensions shares its y; a vertical one its x.
    key = (lambda r: (r.x0 + r.x1) / 2) if vertical else (lambda r: (r.y0 + r.y1) / 2)
    rows: list[list] = []
    for x in sorted(lengths, key=lambda x: key(x[1])):
        if rows and abs(key(rows[-1][-1][1]) - key(x[1])) <= 2.5:
            rows[-1].append(x)
        else:
            rows.append([x])
    out = []
    for row in rows:
        box = fitz.Rect(row[0][1])
        for _, r, _ in row:
            box |= r
        out.append((sum(v for v, _, _ in row), box, [t for _, _, t in row]))
    return out


def _wall_axis(segs, area: fitz.Rect) -> str | None:
    """The way the view's heaviest lines run — its wall. None when unclear."""
    heavy = [s for s in segs if s[4] >= 0.7 and s[3] - s[2] >= 20]
    tot = {"h": 0.0, "v": 0.0}
    for axis, at, s, e, _ in heavy:
        inside = area.y0 <= at <= area.y1 and s < area.x1 and e > area.x0 if axis == "h" \
            else area.x0 <= at <= area.x1 and s < area.y1 and e > area.y0
        if inside:
            tot[axis] += e - s
    if tot["h"] >= 1.5 * tot["v"] and tot["h"] > 0:
        return "h"
    if tot["v"] >= 1.5 * tot["h"] and tot["v"] > 0:
        return "v"
    return None


def detail_width(page, number: str, lines=None) -> tuple[float, str, list[str]] | None:
    """(inches, view title, the lengths summed) for detail `number`'s TYPICAL
    pilaster view, or None when the detail has no such view or it is unclear.
    `lines`: the page's `_display_lines`, when the caller already read them."""
    lines = _display_lines(page) if lines is None else lines
    area = cell(number, lines, page.rect)
    if area is None:
        return None
    titles = [(t, r) for t, r, v, _ in lines if not v and area.contains(r) and VIEW_TITLE.match(t)]
    typical = [(t, r) for t, r in titles if TYPICAL_TITLE.match(t) and not PARTICULAR.search(t)]
    if not typical:
        return None
    segs = _segments(page)
    widths = set()
    found = None
    for title, tr in typical:
        cx = (tr.x0 + tr.x1) / 2
        view = fitz.Rect(cx - TITLE_REACH_PT, max(area.y0, tr.y0 - 2 * TITLE_REACH_PT), cx + TITLE_REACH_PT, tr.y0) & area
        axis = _wall_axis(segs, view)
        if axis is None:
            return None
        rows = []
        for total, box, texts in _rows(lines, view, vertical=axis == "v"):
            rc = ((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)
            # The title the row belongs to is the nearest one below it.
            below = [(r.y0 - rc[1], t) for t, r in titles if r.y0 > rc[1] and abs((r.x0 + r.x1) / 2 - rc[0]) <= TITLE_REACH_PT]
            if total >= MIN_WIDTH_IN and below and min(below)[1] == title:
                rows.append((total, texts))
        if len({t for t, _ in rows}) != 1:
            return None
        widths.add(rows[0][0])
        found = (rows[0][0], title, rows[0][1])
    return found if len(widths) == 1 else None


def fmt(inches: float) -> str:
    ft, inch = divmod(round(inches), 12)
    return f"{ft}'-{inch}\""


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """pilaster_width findings, one per (plan, detail). `every` is the project's
    pages, where the symbols' target sheets are looked up. (findings, notes)."""
    import callouts
    import grid
    import plan_match
    import tag_lengths
    from rfi_checks import Finding, fingerprint, page_label

    sheets = {r.sheet_number.upper(): r for r in (every or pages) if r.sheet_number}
    widths: dict[tuple[str, str], tuple | None] = {}
    read: dict[str, tuple] = {}  # sheet -> (page, lines): a detail sheet is read once, whatever it numbers

    def width_of(sheet: str, number: str):
        key = (sheet.upper(), number)
        if key not in widths:
            if key[0] not in read:
                row = sheets.get(key[0])
                page = open_page(row.document_id, row.page_number) if row else None
                # No element word on the sheet: no pilaster view to read, skip the costly line read.
                read[key[0]] = (page, _display_lines(page)) if page is not None and ELEMENT.search(page.get_text()) else (None, None)
            page, lines = read[key[0]]
            widths[key] = detail_width(page, number, lines) if page is not None else None
        return widths[key]

    out = []
    for row in pages:
        if row.sheet_kind not in (None, "plan"):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None:
            continue
        symbols = [c for c in callouts.any_callouts(callouts.display_words(page))
                   if c["sheet"].upper() in sheets and c["sheet"].upper() != (row.sheet_number or "").upper()]
        symbols = [(c, w) for c in symbols if (w := width_of(c["sheet"], c["detail"]))]
        if not symbols:
            continue
        scales = plan_match.page_scales(page)
        if not scales:
            continue
        ppf = min(scales)
        segs = _segments(page)
        boxes = [b for b in outlines(segs, ppf) if along_wall(b, segs, ppf)]
        if not boxes:
            continue
        try:
            columns, rows_ = grid.page_grid(page)
        except Exception:  # noqa: BLE001 — no grid only costs the location words
            columns, rows_ = {}, {}
        seen = set()
        for c, (want, title, texts) in symbols:
            box = marked((c["x"], c["y"]), boxes, ppf)
            if box is None or (key := (round(box.x0), round(box.y0), c["detail"], c["sheet"])) in seen:
                continue
            seen.add(key)
            axis = along_wall(box, segs, ppf)
            drawn = round((box.width if axis == "h" else box.height) / ppf * 12)
            if abs(drawn - want) < MIN_DIFF_IN:
                continue
            ref = f"{c['detail']}/{c['sheet']}"
            centre = ((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)
            where = tag_lengths.near_grid(centre, columns, rows_)
            at = f" near grid {where}" if where else ""
            chain = " + ".join(texts)
            sums = f"{chain} = {fmt(want)}" if len(texts) > 1 else chain
            label = page_label(row)
            pad = PAD_FT * ppf
            stored = fitz.Rect(box.x0 - pad, box.y0 - pad, box.x1 + pad, box.y1 + pad) * page.derotation_matrix
            stored.normalize()
            out.append(Finding(
                check_type="pilaster_width",
                fingerprint=fingerprint("pilaster_width", row.document_id, str(row.page_number), ref,
                                        f"{round(centre[0] / 10)}:{round(centre[1] / 10)}", str(drawn), str(round(want))),
                confidence="medium",
                subject=f"Pilaster{at} drawn {fmt(drawn)} wide on {label}; {ref} gives {fmt(want)}"[:120],
                question=(f"On {label}, the pilaster{at} that {ref} points to is drawn {fmt(drawn)} wide, but detail "
                          f"{ref} ({title}) dimensions it {sums}. Which width governs?"),
                evidence=[{
                    "documentId": row.document_id, "pageNumber": row.page_number,
                    "combinedPageNumber": row.combined_page_number,
                    "bbox": {"x": round(stored.x0, 2), "y": round(stored.y0, 2), "width": round(stored.width, 2),
                             "height": round(stored.height, 2)},
                    "sheetNumber": row.sheet_number, "chunkId": None, "role": "finding",
                    "quote": f"pilaster drawn {fmt(drawn)}; {ref} {sums}",
                }],
                facts={"sheet": row.sheet_number, "detail": ref, "drawn": fmt(drawn), "detailWidth": fmt(want)},
            ))
    return out, []
