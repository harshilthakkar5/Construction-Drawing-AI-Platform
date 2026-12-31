"""One schedule cell left blank where every other row fills that column. Read off
the drawn table, no model.

Madison 9782 Ops S002, PRECAST LOAD SCHEDULE: every row prints its live and snow
load, or a dash for none; LL4 prints neither.

A row's cells are the gaps between the vertical lines that cross it, so a merged
cell is never two blank ones, and a cell with a stroke in it (a dash or a sketch
drawn as lines) is filled. Two rows blank make the column optional, and a remarks
column always is. Reinforcing columns are out of the user's scope.
"""

from __future__ import annotations

import bisect
import collections
import re

CHECK = "schedule_blank_cell"
_MARK = re.compile(r"[A-Z]{1,4}-?\d{1,3}[A-Z]?(?:[-.]\d{1,2})?")
_SKIP = re.compile(r"REMARK|NOTE|COMMENT|DESCRIPTION|LOCATION|DETAIL|REINF|\bBARS?\b|\bTIES?\b|STIRRUP|HOOK|DOWEL|LAP", re.I)
_REMARK = re.compile(r"REMARK|NOTE|COMMENT", re.I)
MIN_ROWS = 5                    # the blank one and four that fill the column
SAME_PT = 1.5
MAX_ROW_PT = 90.0
MAX_GAP_ROWS = 3.0              # an empty spacer row may part one table's marks
HEAD_PT = 70.0
LABEL_PT = 300.0                # a field name beside its row may be long

Cell = tuple[float, float, float, float]


def row_cells(x: float, y: float, vertical, horizontal) -> list[Cell]:
    """The cells of the table row holding (x, y), the one at x first. `vertical`:
    [(x, y0, y1)], `horizontal`: [(y, x0, x1)], both sorted. Pure."""
    above = [h for h in horizontal if y - MAX_ROW_PT <= h[0] <= y and h[1] - 1 <= x <= h[2] + 1]
    below = [h for h in horizontal if y < h[0] <= y + MAX_ROW_PT and h[1] - 1 <= x <= h[2] + 1]
    if not above or not below:
        return []
    top, bottom = above[-1], below[0]
    xs: list[float] = []
    for v in vertical:  # one that runs the row's whole height
        if v[1] <= top[0] + SAME_PT and v[2] >= bottom[0] - SAME_PT and (not xs or v[0] - xs[-1] > SAME_PT):
            xs.append(v[0])
    first = bisect.bisect_right(xs, x) - 1
    if first < 0:
        return []
    out = []
    for a, b in zip(xs[first:], xs[first + 1:]):
        if not any(h[1] <= a + SAME_PT and h[2] >= b - SAME_PT for h in above[-1:] + [
                h for h in above if abs(h[0] - top[0]) <= SAME_PT]):
            break  # the row's own line stops here: the table ends
        out.append((a, top[0], b, bottom[0]))
    return out


def lone_blanks(rows: list[tuple[str, list[bool]]]) -> list[tuple[int, int]]:
    """(row, column) of each column's one blank cell. `rows`: (mark, filled by
    column). Pure."""
    if len(rows) < MIN_ROWS:
        return []
    out = []
    for k in range(1, len(rows[0][1])):
        blank = [i for i, (_, filled) in enumerate(rows) if not filled[k]]
        if len(blank) == 1:
            out.append((blank[0], k))
    return out


def lone_fields(rows: list[tuple[str, list[bool]]]) -> list[tuple[int, int]]:
    """(row, column) of each mark's one blank field, where no other mark leaves
    that field blank. Pure."""
    out = []
    for i, (_, filled) in enumerate(rows):
        blank = [k for k in range(1, len(filled)) if not filled[k]]
        if len(blank) == 1 and len(filled) >= MIN_ROWS + 1 and all(f[blank[0]] for j, (_, f) in enumerate(rows) if j != i):
            out.append((i, blank[0]))
    return out


def _merged(lines) -> list[tuple[float, float, float]]:
    """Pieces of one straight line joined: [(at, start, end)], sorted. Pure."""
    groups: list[list] = []  # pieces of one line sit up to half a point apart
    for at, a, b in sorted(lines):
        if not groups or at - groups[-1][0] > 0.5:
            groups.append([at, []])
        groups[-1][1].append((min(a, b), max(a, b)))
    out = []
    for at, pieces in groups:
        start, end = None, None
        for a, b in sorted(pieces):
            if end is not None and a <= end + 1:
                end = max(end, b)
                continue
            if end is not None:
                out.append((at, start, end))
            start, end = a, b
        out.append((at, start, end))
    return out


def on_page(words, segs, by_mark: bool = False) -> list[dict]:
    """The lone blank cells of every table of marks: {mark, header, cell, title}.
    `words`: [(x, y, text)] centres in display space. Pure."""
    vertical = _merged((x0, y0, y1) for x0, y0, x1, y1, *_ in segs if abs(x0 - x1) < 0.3 and abs(y0 - y1) > 3)
    horizontal = _merged((y0, x0, x1) for x0, y0, x1, y1, *_ in segs if abs(y0 - y1) < 0.3 and abs(x0 - x1) > 3)
    tables: list[list] = []  # rows whose cells share their sides
    for x, y, text in words:
        if _MARK.fullmatch(text):
            cells = row_cells(x, y, vertical, horizontal)
            if len(cells) >= 3 and sum(cells[0][0] < a < cells[0][2] and cells[0][1] < b < cells[0][3] for a, b, _ in words) == 1:
                same = next((t for t in tables if len(t[0][2]) == len(cells)
                             and all(abs(a[0] - b[0]) <= SAME_PT for a, b in zip(t[0][2], cells))), None)
                if same is None:
                    tables.append(same := [])
                same.append((y, text, cells))
    strokes = [((x0 + x1) / 2, (y0 + y1) / 2) for x0, y0, x1, y1, *_ in segs]
    out = []
    for rows in tables:
        rows.sort(key=lambda r: r[0])
        runs = [[rows[0]]]
        for r in rows[1:]:
            last = runs[-1][-1][2][0]
            if r[2][0][1] - last[3] <= MAX_GAP_ROWS * (last[3] - last[1]):
                runs[-1].append(r)
            else:
                runs.append([r])
        for run in runs:
            if (len(run) < MIN_ROWS and not by_mark) or len({r[1] for r in run}) < len(run):
                continue

            def filled(c):
                return any(c[0] < a < c[2] and c[1] < b < c[3] for a, b, _ in words) or any(
                    c[0] + 2 < a < c[2] - 2 and c[1] + 2 < b < c[3] - 2 for a, b in strokes)

            top, reach = run[0][2], LABEL_PT if by_mark else HEAD_PT

            def heading(c):
                """What the cell before the first row says of column c."""
                lines = [h[0] for h in horizontal if c[1] - reach <= h[0] < c[1] - 3 and h[1] <= c[0] + 1 and h[2] >= c[2] - 1]
                roof = lines[-1] if lines else c[1] - reach
                return " ".join(t for _, _, t in sorted(((round(b), a, t) if not by_mark else (round(a), b, t))
                                                        for a, b, t in words if c[0] < a < c[2] and roof < b < c[1]))

            if by_mark and "MARK" not in heading(top[0]).upper():
                continue  # an ordinary table on its side
            table = [(t, [filled(c) for c in cells]) for _, t, cells in run]
            for i, k in lone_fields(table) if by_mark else lone_blanks(table):
                header = heading(top[k])
                # PC-3 on VA Gainesville SJ-506: no LONG or SHORT bars, "(9) #10 H - 3 EA WAY" under REMARKS.
                # A remark most rows carry ("GALV") says nothing of the blank.
                if any(f and _REMARK.search(heading(c)) and 2 * sum(r[1][n] for r in table) <= len(table)
                       for n, (f, c) in enumerate(zip(table[i][1], top))):
                    continue
                if header and not _SKIP.search(header):
                    out.append({"mark": run[i][1], "header": header, "cell": run[i][2][k], "row": run[i][2],
                                "others": f"its {len(top) - 2} other sizes are given" if by_mark
                                else f"all {len(run) - 1} other rows fill it in"})
    return out


def across(words, segs) -> list[dict]:
    """The same for a schedule with its marks along the top and one field a line
    (9361 S3002-1, RETAINING WALL SCHEDULE): the one field a mark leaves blank
    while it fills MIN_ROWS - 1 others. Read on its side, so a mark's cells are
    a row; one mark is enough, since its own other fields are the comparison."""
    out = []
    for b in on_page([(y, x, t) for x, y, t in words], [(y0, x0, y1, x1) for x0, y0, x1, y1, *_ in segs], by_mark=True):
        for key in ("cell", "row"):
            b[key] = [(c[1], c[0], c[3], c[2]) for c in b[key]] if key == "row" else tuple(b[key][i] for i in (1, 0, 3, 2))
        out.append(b)
    return out


def findings(pages, chunks, open_page) -> tuple[list, list[str]]:
    """schedule_blank_cell findings, one per schedule row."""
    import page_memo
    from rfi_checks import Finding, fingerprint, normalize, page_label
    from slab_openings import _evidence, _segs

    said = collections.defaultdict(str)
    for c in chunks:
        said[c.page_id] += "\n" + c.text
    out, notes = [], []
    for row in pages:
        if row.discipline != "structural" or "SCHEDULE" not in said[row.id].upper():
            continue
        try:
            page = open_page(row.document_id, row.page_number)
            if page is None:
                continue

            def compute():
                m = page.rotation_matrix
                words = []
                for w in page.get_text("words"):
                    a = m.a * (w[0] + w[2]) / 2 + m.c * (w[1] + w[3]) / 2 + m.e
                    words.append((a, m.b * (w[0] + w[2]) / 2 + m.d * (w[1] + w[3]) / 2 + m.f, w[4]))
                segs = _segs(page)
                return on_page(words, segs) + across(words, segs)

            blanks = page_memo.memo("schedule_blanks@3", page, compute)
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Schedules on {page_label(row)}: could not read the drawing ({type(exc).__name__})")
            continue
        by_row = collections.defaultdict(list)
        for b in blanks:
            by_row[b["mark"], round(b["cell"][1])].append(b)
        for (mark, _), cells in by_row.items():
            heads = " and ".join(b["header"] for b in cells[:3])
            box = (cells[0]["row"][0][0], cells[0]["cell"][1], max(b["cell"][2] for b in cells), cells[0]["cell"][3])
            out.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, normalize(row.sheet_number or str(row.page_number)), normalize(mark)),
                confidence="medium",
                subject=f"{mark} on {page_label(row)}: {heads} left blank"[:120],
                question=(f"The schedule on {page_label(row)} leaves {heads} blank for {mark}, while "
                          f"{cells[0]['others']}. What is the value for {mark}?"),
                evidence=[_evidence(row, page, box, 1.0, f"{mark}: {heads} blank", "finding")],
                facts={"mark": mark, "sheet": page_label(row), "columns": heads},
            ))
    return out, notes
