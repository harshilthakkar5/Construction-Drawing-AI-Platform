"""An element tag printed WITHOUT the length every other copy of it carries — no model.

Denver PD RFI 001: S-101A tags its drilled piers "DP24B-8'" (type, then depth)
32 times and once as a bare "DP24B", so that one pier has no depth. The team
assumed 8'-0" and asked. The rule is the sheet's own: when one tag is printed
with a length (MARK-<feet>) at least MIN_WITH times on a sheet and bare at most
MAX_BARE times, the bare copies are missing their length. Measured on 654
sheets (Denver, UT Law, Victaulic) it fires once: that pier.
"""

from __future__ import annotations

import re
from collections import Counter

import fitz

WITH_LENGTH = re.compile(r"^([A-Z]{1,4}\d{1,3}[A-Z]?)-(\d{1,3}'(?:-?\d{1,2}(?: \d/\d)?\")?)$")
MIN_WITH = 5
MAX_BARE = 2
PAD_PT = 18.0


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


def near_grid(at: tuple[float, float], columns: dict[str, float], rows: dict[str, float]) -> str | None:
    """'6/C' for the grid crossing nearest a display-space point, or None with no grid. Pure."""
    if not columns or not rows:
        return None
    col = min(columns, key=lambda k: abs(columns[k] - at[0]))
    row = min(rows, key=lambda k: abs(rows[k] - at[1]))
    return f"{col}/{row}"


def findings(pages, chunks, open_page) -> tuple[list, list[str]]:
    """tag_missing_length findings, one per (sheet, mark). (findings, notes)."""
    import callouts
    import grid
    from rfi_checks import Finding, fingerprint, page_label

    out = []
    for row in pages:
        if row.sheet_kind not in (None, "plan"):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None:
            continue
        words = callouts.display_words(page)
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
            evidence = []
            for w in bare:
                r = fitz.Rect(callouts._stored(w))
                evidence.append({
                    "documentId": row.document_id, "pageNumber": row.page_number,
                    "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
                    "bbox": {"x": round(r.x0 - PAD_PT, 2), "y": round(r.y0 - PAD_PT, 2),
                             "width": round(r.width + 2 * PAD_PT, 2), "height": round(r.height + 2 * PAD_PT, 2)},
                    "chunkId": None, "quote": mark, "role": "finding",
                })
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
    return out, []
