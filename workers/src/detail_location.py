"""A detail titled for a grid location the plan pointing at it does not have —
read off the PDFs, no model.

Denver PD RFI 002 Q2 ("verify pilaster size at grid 8/C"): on S-101B the
section symbol at 8/C points to detail 10/S-323, which is titled "PILASTER AT
8/B.7". S-101B has no grid line B.7, and the detail prints no size for the
pilaster, so nothing says which pilaster it shows or how big the one at 8/C is.

Detail side: on the symbol's target sheet a detail's title is the text on the
row of its big number (`pilaster_width._numbers`, a Revit title row
"10 | 3/4" = 1'-0" | PILASTER AT 8/B.7"). Only a title saying "AT <a>/<b>"
with grid-shaped names counts.

Plan side: the plan's grid (`grid.page_grid`) must be read with at least
MIN_AXIS names each way, and a name in the title must be on NEITHER axis of ANY
plan pointing at that detail. A partial plan that simply does not reach the
line is the false finding this guards against; a missed finding is found the
normal way.
"""

from __future__ import annotations

import re

MIN_AXIS = 3
ROW_PT = 12.0        # a title line shares its number's row within this
REACH_PT = 1000.0    # and starts this close to its right
PAD_PT = 30.0

LABEL = r"(?:[A-Z]{1,2}(?:\.\d{1,2})?|\d{1,3}(?:\.\d{1,2})?[A-Z]?)"
# "AT 8/B.7", "AT GRID 1/A & 7/A"; never a sheet ("AT 3/S-201" has a dash, "S2.01" letters then digits).
AT = re.compile(r"\bAT\s+(?:GRIDS?\s+)?(.+)$", re.I)
PAIR = re.compile(rf"(?<![A-Z0-9.\-/])({LABEL})\s*/\s*({LABEL})(?![A-Z0-9.\-/])")


def titles(lines) -> dict[str, tuple[str, list[tuple[str, str]]]]:
    """{detail number: (title, [(a, b) grid pairs])} for titles naming a grid
    location. `lines`: `pilaster_width._display_lines`. Pure."""
    from pilaster_width import _numbers

    nums = _numbers(lines)
    out = {}
    for n, r in nums:
        cy = (r.y0 + r.y1) / 2
        right = min((o.x0 for _, o in nums if o.x0 > r.x1 and abs(o.y0 - r.y0) < 40), default=r.x1 + REACH_PT)
        row = [t for t, lr, v, _ in sorted(lines, key=lambda x: x[1].x0)
               if not v and abs((lr.y0 + lr.y1) / 2 - cy) <= ROW_PT and r.x1 < lr.x0 < min(right, r.x1 + REACH_PT)]
        for t in row:
            at = AT.search(t.upper())
            pairs = PAIR.findall(at.group(1)) if at else []
            if pairs:
                out[n] = (t.strip(), pairs)
                break
    return out


def absent(pairs, grids) -> list[str]:
    """Names in `pairs` found on no grid in `grids` [(columns, rows)]; [] unless
    every grid is read well enough to say. Pure."""
    if not grids or any(len(c) < MIN_AXIS or len(r) < MIN_AXIS for c, r in grids):
        return []
    names = {n.upper() for c, r in grids for n in (*c, *r)}
    return sorted({x for p in pairs for x in p if x.upper() not in names})


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """detail_location findings, one per (detail sheet, detail). `every` is the
    project's pages, where the symbols' target sheets are looked up. (findings, notes)."""
    import fitz

    import callouts
    import grid
    import tag_lengths
    from pilaster_width import _display_lines
    from rfi_checks import Finding, fingerprint, page_label

    sheets = {r.sheet_number.upper(): r for r in (every or pages) if r.sheet_number}
    read: dict[str, dict] = {}

    def titled(sheet: str) -> dict:
        if sheet not in read:
            row = sheets.get(sheet)
            page = open_page(row.document_id, row.page_number) if row else None
            # Cheap test first: a sheet with no " AT " in its text has no such title.
            read[sheet] = titles(_display_lines(page)) if page is not None and " AT " in page.get_text().upper() else {}
        return read[sheet]

    places: dict[tuple[str, str], list] = {}
    for row in pages:
        if row.sheet_kind not in (None, "plan"):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None:
            continue
        own = (row.sheet_number or "").upper()
        symbols = [c for c in callouts.any_callouts(callouts.display_words(page))
                   if c["sheet"].upper() in sheets and c["sheet"].upper() != own
                   and c["detail"] in titled(c["sheet"].upper())]
        if not symbols:
            continue
        try:
            columns, rows_ = grid.page_grid(page)
        except Exception:  # noqa: BLE001 — an unread grid says nothing
            continue
        for c in symbols:
            places.setdefault((c["sheet"].upper(), c["detail"]), []).append((row, page, c, columns, rows_))

    out = []
    for (sheet, number), where in places.items():
        title, pairs = read[sheet][number]
        missing = absent(pairs, [(cols, rws) for _, _, _, cols, rws in where])
        if not missing:
            continue
        ref = f"{number}/{sheet}"
        target = sheets[sheet]
        evidence, called = [], []
        for row, page, c, cols, rws in where:
            at = tag_lengths.near_grid((c["x"], c["y"]), cols, rws)
            called.append(f"{page_label(row)}" + (f" at grid {at}" if at else ""))
            x0, y0, x1, y1 = c["rect"]
            box = fitz.Rect(x0 - PAD_PT, y0 - PAD_PT, x1 + PAD_PT, y1 + PAD_PT) * page.derotation_matrix
            box.normalize()
            evidence.append({
                "documentId": row.document_id, "pageNumber": row.page_number,
                "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
                "bbox": {"x": round(box.x0, 2), "y": round(box.y0, 2), "width": round(box.width, 2),
                         "height": round(box.height, 2)},
                "chunkId": None, "role": "finding", "quote": f"{ref}" + (f" at {at}" if at else ""),
            })
        evidence.append({
            "documentId": target.document_id, "pageNumber": target.page_number,
            "combinedPageNumber": target.combined_page_number, "sheetNumber": target.sheet_number,
            "bbox": None, "chunkId": None, "role": "context", "quote": f"{ref}: {title}",
        })
        plans = sorted({page_label(r) for r, *_ in where})
        names = " or ".join(missing)
        loc = called[0].split(" at grid ")[1] if " at grid " in called[0] else None
        ask = (f"Does {ref} show the element at grid {loc}, and what are its size and location there?" if loc
               else f"Which location does {ref} show, and what are the element's size and location there?")
        out.append(Finding(
            check_type="detail_location",
            fingerprint=fingerprint("detail_location", sheet, number, *missing),
            confidence="medium",
            subject=f"Detail {ref} titled {title}; no grid {names} on {', '.join(plans)}"[:120],
            question=(f"{'; '.join(sorted(set(called)))} points to detail {ref}, titled \"{title}\", but "
                      f"{', '.join(plans)} {'has' if len(plans) == 1 else 'have'} no grid {names}. {ask}"),
            evidence=evidence[:6],
            facts={"sheet": sheet, "detail": ref, "title": title, "missing": missing, "from": plans},
        ))
    return out, []
