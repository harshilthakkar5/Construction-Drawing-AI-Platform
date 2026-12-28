"""An element tag printed WITHOUT the length every other copy of it carries — no model.

Denver PD RFI 001: S-101A tags its drilled piers "DP24B-8'" (type, then depth)
32 times and once as a bare "DP24B", so that one pier has no depth. The team
assumed 8'-0" and asked. The rule is the sheet's own: when one tag is printed
with a length (MARK-<feet>) at least MIN_WITH times on a sheet and bare at most
MAX_BARE times, the bare copies are missing their length. Measured on 654
sheets (Denver, UT Law, Victaulic) it fires once: that pier.

A set may tag in a BOX instead, the mark over its length ("PC2" over "31'-0\""). The
San Diego VA hospital prints a pile length under 76 pile cap marks and a dash under three
(two caps). There the count is the project's, since one plan may hold only the blank one.
"""

from __future__ import annotations

import re
from collections import Counter

import fitz

WITH_LENGTH = re.compile(r"^([A-Z]{1,4}\d{1,3}[A-Z]?)-(\d{1,3}'(?:-?\d{1,2}(?: \d/\d)?\")?)$")
MIN_WITH = 5
MAX_BARE = 2
PAD_PT = 18.0

BOX_MARK = re.compile(r"^([A-Z]{1,3})\d{1,3}[A-Z]?$")
BOX_LENGTH = re.compile(r"^\d{1,3}'(?:-?\d{1,2}(?:\d/\d)?\"?)?$")
BLANK = {"-", "--", "–", "—"}
MIN_BOXES = 20  # box tags of one family printed with a length, over the project's plans
MAX_BLANK = 4


def bare_tags(words: list[tuple]) -> list[tuple[str, int, str, list[tuple]]]:
    """(mark, copies with a length, the commonest length, the bare copies) per mark a sheet
    prints with a length at least MIN_WITH times and bare 1..MAX_BARE times. Pure."""
    lengths: dict[str, Counter] = {}
    for w in words:
        m = WITH_LENGTH.match(w[4])
        if m:
            lengths.setdefault(m.group(1), Counter())[m.group(2)] += 1
    out = []
    for mark, seen in lengths.items():
        n = sum(seen.values())
        bare = [w for w in words if w[4] == mark]
        if n >= MIN_WITH and 1 <= len(bare) <= MAX_BARE:
            out.append((mark, n, seen.most_common(1)[0][0], bare))
    return out


def box_tags(words: list[tuple]) -> list[tuple[tuple, str]]:
    """(mark word, the length or dash printed right under it) for each boxed tag. Pure."""
    out = []
    cells = [w for w in words if w[4] in BLANK or BOX_LENGTH.match(w[4])]
    for mark in words:
        if not BOX_MARK.match(mark[4]):
            continue
        high, middle = mark[3] - mark[1], (mark[0] + mark[2]) / 2
        under = [w for w in cells if 0.3 * high < w[1] - mark[1] < 2.2 * high
                 and abs((w[0] + w[2]) / 2 - middle) < 1.2 * high]
        if under:
            out.append((mark, min(under, key=lambda w: w[1])[4]))
    return out


def near_grid(at: tuple[float, float], columns: dict[str, float], rows: dict[str, float]) -> str | None:
    """'6/C' for the grid crossing nearest a display-space point, or None with no grid. Pure."""
    if not columns or not rows:
        return None
    col = min(columns, key=lambda k: abs(columns[k] - at[0]))
    row = min(rows, key=lambda k: abs(rows[k] - at[1]))
    return f"{col}/{row}"


def findings(pages, chunks, open_page) -> tuple[list, list[str]]:
    """tag_missing_length findings: one per (sheet, mark), and one per family of box tags. (findings, notes)."""
    import callouts
    import grid
    import pier_geometry
    from rfi_checks import Finding, fingerprint, page_label

    def piece(row, w, quote):
        r = fitz.Rect(callouts._stored(w))
        return {
            "documentId": row.document_id, "pageNumber": row.page_number,
            "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
            "bbox": {"x": round(r.x0 - PAD_PT, 2), "y": round(r.y0 - PAD_PT, 2),
                     "width": round(r.width + 2 * PAD_PT, 2), "height": round(r.height + 2 * PAD_PT, 2)},
            "chunkId": None, "quote": quote, "role": "finding",
        }

    out = []
    boxes: dict[str, list] = {}  # family letters -> [(row, page, mark word, cell)]
    for row in pages:
        if row.sheet_kind not in (None, "plan"):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None:
            continue
        words = callouts.display_words(page)
        if row.discipline == "structural":
            for mark, cell in box_tags(words):
                boxes.setdefault(BOX_MARK.match(mark[4]).group(1), []).append((row, page, mark, cell))
        hits = bare_tags(words)
        if not hits:
            continue
        try:
            columns, rows = grid.page_grid(page)
        except Exception:  # noqa: BLE001 — a grid that cannot be read only costs the place name
            columns, rows = {}, {}
        label = page_label(row)
        for mark, n, length, bare in hits:
            places = [near_grid(((w[0] + w[2]) / 2, (w[1] + w[3]) / 2), columns, rows) for w in bare]
            where = ", ".join(f"near grid {p}" for p in places if p) or "on the plan"
            evidence = [piece(row, w, mark) for w in bare]
            many = len(bare) > 1
            out.append(Finding(
                check_type="tag_missing_length",
                fingerprint=fingerprint("tag_missing_length", row.document_id, str(row.page_number), mark,
                                        *sorted(f"{round(w[0] / 10)}:{round(w[1] / 10)}" for w in bare)),
                confidence="high",
                subject=f"{mark} with no length on {label}"[:120],
                question=(f"On {label}, {mark} is tagged with its length {n} times (\"{mark}-{length}\" most often), "
                          f"but {'these copies are' if many else 'one copy is'} printed as \"{mark}\" with no length "
                          f"({where}). What length applies there?"),
                evidence=evidence,
                facts={"sheet": row.sheet_number, "mark": mark, "length": length, "count": n},
            ))
    for family, seen in boxes.items():
        blank = [b for b in seen if b[3] in BLANK]
        lengths = len(seen) - len(blank)
        if lengths < MIN_BOXES or not 1 <= len(blank) <= MAX_BLANK:
            continue
        example = next(f"{m[4]} / {cell}" for _, _, m, cell in seen if cell not in BLANK)
        places = []
        for row, page, mark, _ in blank:
            try:
                at, straight = ((mark[0] + mark[2]) / 2, (mark[1] + mark[3]) / 2), pier_geometry.straight_lines(page)
                columns, rows = grid.page_grid(page)
                # A line drawn at a slant is not where its bubble is printed.
                near = near_grid(at, {k: v for k, v in columns.items() if pier_geometry.line_beside(at, "column", v, straight)},
                                 {k: v for k, v in rows.items() if pier_geometry.line_beside(at, "row", v, straight)})
            except Exception:  # noqa: BLE001 — as above
                near = None
            places.append(f"{mark[4]} on {page_label(row)}" + (f" near grid {near}" if near else ""))
        marks = sorted({b[2][4] for b in blank})
        out.append(Finding(
            check_type="tag_missing_length",
            fingerprint=fingerprint("tag_missing_length", "box", family, *sorted(
                f"{row.sheet_number}:{round(m[0] / 10)}:{round(m[1] / 10)}" for row, _, m, _ in blank)),
            confidence="high",
            subject=f"{', '.join(marks)} tagged with a dash where the others print a length"[:120],
            question=(f"The plans print a length or elevation under {lengths} {family} tags (for example \"{example}\"), "
                      f"but {len(blank)} show a dash there: {'; '.join(places)}. What length applies there?"),
            evidence=[piece(row, m, f"{m[4]} -") for row, _, m, _ in blank],
            facts={"mark": marks[0], "count": lengths},
        ))
    return out, []
