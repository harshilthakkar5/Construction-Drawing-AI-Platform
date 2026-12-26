"""Check: one straight foundation wall cut by two different sections of the same name,
far apart, with nothing saying where one stops and the other starts — no model.

Madison 9361 bidder Q30: S1000-B-1 cuts 5/S3002-1 near one end of the wall along grid K
and 4/S3002-1 some 86 ft further along the same wall. Both are titled BASEMENT WALL
SECTION, and they differ at the top of the wall (a corbel against a curb), so nobody can
tell what to build between them (the answer added extent arrows).

Walls and symbols are read as section_cuts.py reads them. Only when both sections are on
one sheet and carry the SAME title (a title of its own, "FOUNDATION WALL AT RAMP", says
where a section applies), the two cuts are MIN_GAP_FT apart along one unbroken wall no
other wall ends against between them, and it is not cut again in between. A note saying EXTENT(S) on the plan answers it.
"""

from __future__ import annotations

import math
import re

import fitz

import section_cuts

CHECK = "section_extent_unclear"
MIN_GAP_FT = 40.0   # closer, the change is somewhere a reader can see on the plan
MIN_SOLID = 0.9     # a face of the wall is drawn at least this much of the way from cut to cut
SIDE_WALL_FT = 6.0  # a wall ending against this one runs back at least this far
_EXTENT = re.compile(r"\bEXTENTS?\s+OF\b", re.I)


def unclear(runs, symbols: list[dict], titles: dict, ppf: float, solid) -> list[tuple[dict, dict, float]]:
    """(one section, the next different one, feet between them) along each wall.
    `titles`: (detail, sheet) → title. `solid(p, q)` says the wall is drawn unbroken from
    p to q with no other wall meeting it: the line finder breaks a wall into other pieces each time, so its pieces only
    say where a wall lies. Pure over its inputs."""
    near = section_cuts.NEAR_FT * ppf
    out, seen = [], set()
    for run in sorted(runs, key=lambda r: -math.dist(*r)):
        length = math.dist(*run)
        (x0, y0), (x1, y1) = run
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        if min(abs(ux), abs(uy)) < 0.005:  # level or upright, but for a pixel at one end
            ux, uy = (round(ux), round(uy))
        on = sorted(((t, i) for i, s in enumerate(symbols)
                     for t, off in [section_cuts._along((s["x"], s["y"]), run)] if off <= near))
        for (t0, i), (t1, j) in zip(on, on[1:]):
            a, b = symbols[i], symbols[j]
            name = titles.get((a["detail"], a["sheet"]))
            if (a["sheet"] != b["sheet"] or a["detail"] == b["detail"] or not name
                    or name != titles.get((b["detail"], b["sheet"])) or t1 - t0 < MIN_GAP_FT * ppf
                    or not (-ppf <= t0 <= length + ppf or -ppf <= t1 <= length + ppf) or (i, j) in seen or (j, i) in seen):
                continue
            seen.add((i, j))
            p, q = ((x0 + ux * t, y0 + uy * t) for t in (t0, t1))
            if solid(p, q):
                out.append((a, b, (t1 - t0) / ppf))
    return out


def drawn_solid(img, p, q, ppf: float) -> bool:
    """Both faces of a wall drawn from p to q (display points) in the plan's picture, and no
    other wall ending against it on the way: that is where a reader sees the section change."""
    import numpy as np

    z, length = section_cuts.ZOOM, math.dist(p, q)
    ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
    along = np.arange(0.0, length, 1 / z)

    def dark(offsets):
        """Dark or not, one row per offset across the wall, one column per point along it."""
        off = np.asarray(offsets)[:, None]
        xs = np.clip(((p[0] + ux * along - uy * off) * z).astype(int), 0, img.shape[1] - 1)
        ys = np.clip(((p[1] + uy * along + ux * off) * z).astype(int), 0, img.shape[0] - 1)
        return img[ys, xs] < 128

    across = np.arange(-1.5 * ppf, 1.5 * ppf, 1 / z)
    faces = across[dark(across).mean(axis=1) >= MIN_SOLID]
    low, high = section_cuts.MIN_WALL_IN / 12 * ppf, section_cuts.MAX_WALL_IN / 12 * ppf
    if not len(faces) or faces[-1] - faces[0] < low:
        return False
    for side in (-1, 1):
        beyond = np.arange(section_cuts.JOIN_FT * ppf, SIDE_WALL_FT * ppf, 1 / z) * side
        lines = along[dark(beyond).mean(axis=0) >= MIN_SOLID]
        if len(lines) and any(low <= b - a <= high for a in lines for b in lines):
            return False
    return True


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """section_extent_unclear findings: one per pair of sections. `every`: the whole
    project's pages when `pages` is a review's few. (findings, notes)."""
    import callouts
    import detail_map
    import pier_caps
    import plan_match
    import review_aids
    from rfi_checks import Finding, _cap, fingerprint, normalize, page_label

    by_sheet = {normalize(p.sheet_number): p for p in every or pages if p.sheet_number}
    titles: dict[str, dict] = {}

    def titled(sheet: str) -> dict:
        key = normalize(sheet)
        if key not in titles:
            row = by_sheet.get(key)
            page = open_page(row.document_id, row.page_number) if row else None
            lines = review_aids._display_lines(page) if page is not None else []
            read = detail_map.own_titles(lines, row and row.sheet_number) | {n: t for n, t, _ in review_aids.detail_titles(lines) if n}
            titles[key] = {n: " ".join(t.upper().split()) for n, t in read.items()}
        return titles[key]

    out: list[Finding] = []
    for row in pages:
        if row.discipline != "structural" or row.sheet_kind not in (None, "plan", "other"):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None or not pier_caps.is_foundation(row.region_text, page) or _EXTENT.search(page.get_text()):
            continue
        scales = plan_match.page_scales(page)
        words = callouts.display_words(page)
        symbols = callouts.any_callouts(words)
        if not scales or len(symbols) < section_cuts.MIN_SYMBOLS:
            continue
        ppf = min(scales)
        # Rendering the plan is the slow part, so only when two sections of one name are on it at all.
        names = {(s["detail"], s["sheet"]): t for s in symbols if (t := titled(s["sheet"]).get(s["detail"]))}
        if len(set(names.values())) == len(names):
            continue
        img = section_cuts.render(page)
        for a, b, gap in unclear(section_cuts.read_runs(page, ppf, img), symbols, names, ppf,
                                 lambda p, q: drawn_solid(img, p, q, ppf)):
            sections = by_sheet[normalize(a["sheet"])]
            first, second = f"{a['detail']}/{a['sheet']}", f"{b['detail']}/{b['sheet']}"
            title = names[(a["detail"], a["sheet"])]

            def at(symbol):
                x0, y0, x1, y1 = symbol["rect"]
                return {"documentId": row.document_id, "pageNumber": row.page_number,
                        "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
                        "bbox": {"x": round(x0, 2), "y": round(y0, 2), "width": round(x1 - x0, 2), "height": round(y1 - y0, 2)},
                        "chunkId": None, "quote": f"section {symbol['detail']}/{symbol['sheet']}", "role": "finding"}

            out.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, row.sheet_number or f"{row.document_id}:{row.page_number}", *sorted((first, second))),
                confidence="medium",
                subject=f"Extent of sections {first} and {second} along one wall on {page_label(row)} is not shown"[:120],
                question=(f"{page_label(row)} cuts {first} and {second}, both titled {title}, through the same straight foundation "
                          f"wall about {round(gap)} ft apart, and nothing on the plan shows where one section changes to the other. "
                          "Please show the extent of each section along this wall."),
                evidence=[at(a), at(b), {"documentId": sections.document_id, "pageNumber": sections.page_number,
                                         "combinedPageNumber": sections.combined_page_number, "sheetNumber": sections.sheet_number,
                                         "bbox": None, "chunkId": None, "quote": f"{first} and {second}: {title}", "role": "context"}],
                facts={"sheet": row.sheet_number, "sections": [first, second], "title": title, "gapFt": round(gap)},
            ))
    notes: list[str] = []
    return _cap(CHECK, out, notes), notes
