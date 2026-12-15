"""A detail view drawn for named grid locations that sizes nothing ("SEE PLAN"),
where the plans pointing at it print no length at those crossings — read off
the PDFs, no model.

Denver PD RFI 002 Q1: detail 6/S-323 has a view titled "CORNER PILASTER AT 1/A
& 7/A". Its only distances (column centre to grid) read "SEE PLAN" and it
dimensions no pilaster; at 1/A and 7/A, S-101A and S-101B print only the wall
thickness and a beam-face offset, several feet off. So nothing gives the corner
pilasters' size or place.

Detail side: a view title is a BOLD line (a CAD view title; notes are not bold,
and a sheet with no bold titles finds nothing) reading "<element> AT <a>/<b> [& <c>/<d> …]" with grid-shaped
names. What belongs to it is what lies above it, within TITLE_REACH_PT across,
with no other bold title nearer below. It counts only when it prints a
bare "SEE PLAN" where a length belongs and no length of MIN_LENGTH_IN or more.

Plan side: every plan with a symbol pointing at the detail and a grid holding
both names of a pair. A crossing is answered when any length is printed within
ANSWER_FT of it; the finding needs at least one unanswered crossing on every
such plan. A plan without the names (a partial plan, or a name no grid has —
`detail_location`'s finding) says nothing.
"""

from __future__ import annotations

import math
import re

TITLE_REACH_PT = 260.0  # a view's dimensions lie this close across to its title
MIN_LENGTH_IN = 12.0    # shorter lengths are cover and clearances ("3" TYP"), not sizes
ANSWER_FT = 4.0         # a length printed this close to a crossing may give its size or place
PAD_FT = 4.0

# "SEE PLAN" printed as a dimension's text (review_aids._DEFERRED); "T.O.C. SEE PLAN" is an elevation.
DEFERRED = re.compile(r"^SEE\s+PLANS?$", re.I)


def bold_lines(page) -> list[tuple[str, object]]:
    """(text, display rect) of every horizontal line printed in a bold font —
    a CAD view title; notes and dimension text are not bold."""
    import fitz

    m = page.rotation_matrix
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["text"].strip()]
            dx, dy = line["dir"]
            if not spans or abs(dx * m.b + dy * m.d) > abs(dx * m.a + dy * m.c):
                continue
            if all(s["flags"] & 16 or "bold" in s["font"].lower() for s in spans):
                text = " ".join(s["text"].strip() for s in spans)
                if re.search(r"[A-Z]{3}", text):
                    out.append((text, fitz.Rect(line["bbox"]) * m))
    return out


def views(lines, titles) -> list[tuple[str, list[tuple[str, str]], object]]:
    """[(title, grid pairs, the view's box)] for views titled at grid locations
    that defer their sizes and print none. `lines`: `pilaster_width._display_lines`;
    `titles`: `bold_lines`. Pure."""
    import fitz

    import rfi_review
    from detail_location import AT, PAIR

    def owner(cx, cy):
        below = [(r.y0 - cy, t, r) for t, r in titles
                 if r.y0 > cy and abs((r.x0 + r.x1) / 2 - cx) <= TITLE_REACH_PT and r.y0 - cy <= 2 * TITLE_REACH_PT]
        return min(below, key=lambda b: b[0])[1:] if below else None

    owned: dict[str, list] = {}
    for t, r, v, _ in lines:
        o = owner((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
        if o:
            owned.setdefault(id(o[1]), []).append((t.strip(), r))
    out = []
    for title, tr in titles:
        at = AT.search(title.upper())
        pairs = PAIR.findall(at.group(1)) if at else []
        mine = owned.get(id(tr), [])
        if not pairs or not any(DEFERRED.match(t) for t, _ in mine):
            continue
        if any((n := rfi_review.parse_length(t)) and n >= MIN_LENGTH_IN for t, _ in mine):
            continue  # the view sizes something itself
        box = fitz.Rect(tr)
        for _, r in mine:
            box |= r
        out.append((title, pairs, box))
    return out


def crossing(pair, columns: dict, rows: dict) -> tuple[str, tuple[float, float]] | None:
    """('1/A', display point) for a pair written either way round, or None when
    the grid lacks a name. Pure."""
    a, b = (x.upper() for x in pair)
    cols = {k.upper(): x for k, x in columns.items()}
    rws = {k.upper(): y for k, y in rows.items()}
    if a in cols and b in rws:
        return f"{a}/{b}", (cols[a], rws[b])
    if b in cols and a in rws:
        return f"{b}/{a}", (cols[b], rws[a])
    return None


def answered(at: tuple[float, float], lines, ppf: float) -> bool:
    """Any length printed within ANSWER_FT of a crossing. Pure over lines."""
    import rfi_review

    for t, r, _, _ in lines:
        if rfi_review.parse_length(t) and math.dist(at, ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)) <= ANSWER_FT * ppf:
            return True
    return False


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """deferred_at_grid findings, one per detail view. `every` is the project's
    pages, where the symbols' target sheets are looked up. (findings, notes)."""
    import fitz

    import callouts
    import grid
    import plan_match
    from pilaster_width import _display_lines, _numbers, cell
    from rfi_checks import Finding, fingerprint, page_label

    sheets = {r.sheet_number.upper(): r for r in (every or pages) if r.sheet_number}
    read: dict[str, dict] = {}

    def detail_views(sheet: str) -> dict:
        """{detail number: [(title, pairs, box)]} for one detail sheet, read once."""
        if sheet not in read:
            row = sheets.get(sheet)
            page = open_page(row.document_id, row.page_number) if row else None
            text = page.get_text().upper() if page is not None else ""
            found: dict[str, list] = {}
            if " AT " in text and "SEE PLAN" in text:  # cheap test before the line and stroke read
                lines = _display_lines(page)
                for title, pairs, box in views(lines, bold_lines(page)):
                    for n, _ in _numbers(lines):
                        c = cell(n, lines, page.rect)
                        if c is not None and c.contains(box):
                            found.setdefault(n, []).append((title, pairs, box))
                            break
            read[sheet] = found
        return read[sheet]

    places: dict[tuple[str, str], list] = {}
    for row in pages:
        if row.sheet_kind not in (None, "plan"):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None:
            continue
        own = (row.sheet_number or "").upper()
        targets = {(c["sheet"].upper(), c["detail"]) for c in callouts.any_callouts(callouts.display_words(page))
                   if c["sheet"].upper() in sheets and c["sheet"].upper() != own
                   and detail_views(c["sheet"].upper()).get(c["detail"])}
        if not targets:
            continue
        scales = plan_match.page_scales(page)
        try:
            columns, rows_ = grid.page_grid(page)
        except Exception:  # noqa: BLE001 — an unread grid says nothing
            continue
        if not scales or not columns or not rows_:
            continue
        lines = _display_lines(page)
        for t in targets:
            places.setdefault(t, []).append((row, page, columns, rows_, lines, min(scales)))

    out = []
    for (sheet, number), where in places.items():
        target = sheets[sheet]
        ref = f"{number}/{sheet}"
        for title, pairs, vbox in read[sheet][number]:
            open_at, evidence, plans = [], [], []
            for row, page, cols, rws, lines, ppf in where:
                here = [x for p in pairs if (x := crossing(p, cols, rws))]
                if len(here) != len(pairs):
                    continue  # a name this plan has no grid line for
                missing = [(name, pt) for name, pt in here if not answered(pt, lines, ppf)]
                if not missing:
                    break  # this plan gives a length at every crossing: the detail is answered
                plans.append(page_label(row))
                for name, (x, y) in missing:
                    if name not in open_at:
                        open_at.append(name)
                    pad = PAD_FT * ppf
                    box = fitz.Rect(x - pad, y - pad, x + pad, y + pad) * page.derotation_matrix
                    box.normalize()
                    evidence.append({
                        "documentId": row.document_id, "pageNumber": row.page_number,
                        "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
                        "bbox": {"x": round(box.x0, 2), "y": round(box.y0, 2), "width": round(box.width, 2),
                                 "height": round(box.height, 2)},
                        "chunkId": None, "role": "finding", "quote": f"grid {name}: no dimension printed",
                    })
            else:
                if not open_at:
                    continue
                dpage = open_page(target.document_id, target.page_number)
                vb = vbox * dpage.derotation_matrix if dpage is not None else vbox
                vb.normalize()
                evidence.insert(0, {
                    "documentId": target.document_id, "pageNumber": target.page_number,
                    "combinedPageNumber": target.combined_page_number, "sheetNumber": target.sheet_number,
                    "bbox": {"x": round(vb.x0, 2), "y": round(vb.y0, 2), "width": round(vb.width, 2),
                             "height": round(vb.height, 2)},
                    "chunkId": None, "role": "finding", "quote": f"{ref} {title}: SEE PLAN",
                })
                element = re.split(r"\s+AT\s+", title, maxsplit=1, flags=re.I)[0].strip().lower()
                at = " and ".join(open_at)
                on = ", ".join(plans)
                out.append(Finding(
                    check_type="deferred_at_grid",
                    fingerprint=fingerprint("deferred_at_grid", sheet, number, title.upper(), *sorted(open_at)),
                    confidence="medium",
                    subject=(f"{element.capitalize()} at {at}: {ref} says SEE PLAN, {on} "
                             f"give{'s' if len(plans) == 1 else ''} no dimension")[:120],
                    question=(f"Detail {ref} (\"{title}\") gives its dimensions only as SEE PLAN, and {on} "
                              f"{'prints' if len(plans) == 1 else 'print'} no dimension at grid {at}. "
                              f"What are the size and location of the {element} at {at}?"),
                    evidence=evidence[:6],
                    facts={"sheet": sheet, "detail": ref, "title": title, "at": open_at, "from": plans},
                ))
    return out, []
