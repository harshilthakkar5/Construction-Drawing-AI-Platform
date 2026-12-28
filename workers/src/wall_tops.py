"""Check: site walls whose top elevation the grading plan leaves out — no model.

A wall detail prints no top elevation and sends the reader to the grading plan for
it. Madison 8595's L500 says "SEE GRADING PLAN FOR TOP OF WALL"; L100 calls out four
such walls and L200, the grading plan, prints two TW elevations. A bidder asked, and
Addendum 4 added "Top of Wall Elevations to all remaining seatwalls".

Precision over recall:
  * a detail sheet must hand the top of wall to the grading, site or civil plan;
  * a wall counts only where a civil or landscape plan labels it as a wall beside a
    symbol pointing at that sheet, or in the same words as one that does, and never
    when it is existing or removed;
  * every elevation tagged as a top of wall on any civil or landscape plan counts as
    an answer, and one wall with a top at each end hides a wall with none;
  * a set with no grading plan, or one read by OCR, says nothing.
Foundation walls are left alone: a top holds round corners, at doors only, or in a
general note, so "no T/W near this wall" is nearly always answered (9502, 9610, 9361).
"""

from __future__ import annotations

import collections
import math
import re

import fitz

CHECK = "wall_top_missing"
NEAR_PT = 60.0  # a wall label this close to its detail symbol
MAX_EVIDENCE = 5

_TOP = r"(?:TOP\s+OF\s+(?:\w+\s+)?WALLS?|T\.?\s?O\.?\s?W(?:ALLS?)?\b\.?|T/\s?W(?:ALLS?)?\b|TW(?![A-Z]))"
_PLAN = r"(?:GRADING|SITE|CIVIL)(?:\s+(?:GRADING\s+)?(?:PLANS?|DRAWINGS?|DWGS?))?"
_SEE = r"(?:SEE|REFER\s+TO|REF\.?(?:\s+TO)?|PER)\s+"
_DEFERS = re.compile(rf"\b{_SEE}{_PLAN}\s+FOR\s+{_TOP}|(?<![A-Z0-9]){_TOP}\W{{0,3}}(?:EL\w*\W{{0,3}})?{_SEE}{_PLAN}\b")
_GIVEN = re.compile(rf"(?<![A-Z0-9]){_TOP}\W{{0,4}}(?:EL\w*\W{{0,3}})?\d{{2,4}}(?:\.\d|\s?')"
                    rf"|\d{{2,4}}\.\d+\W{{0,3}}{_TOP}")
_GRADING = re.compile(r"(?m)^(?!.*\b(?:SEE|REFER|PER)\b).{0,40}\bGRADING\b.{0,20}\bPLAN\b")
_WALL = re.compile(r"\b(?:SEAT|RETAINING|FREE\s?STANDING|PLANTER|SITE|SCREEN|BLOCK)\s?-?\s?WALLS?\b")
_NOT_NEW = re.compile(r"\b(?:EX|EXIST|EXISTING|REMOVE|DEMO\w*|SALVAGE)\b|\(E\)")


def walls_called_out(lines, symbols) -> list:
    """The display rects of the wall labels standing beside one of `symbols`
    ((x, y) points), and of the labels reading the same. `lines`: (text, rect). Pure."""
    labels = [(" ".join(t.upper().split()), r) for t, r in lines]
    labels = [(t, r) for t, r in labels if _WALL.search(t) and not _NOT_NEW.search(t)]
    beside = {t for t, r in labels for x, y in symbols
              if math.hypot(max(r.x0 - x, 0, x - r.x1), max(r.y0 - y, 0, y - r.y1)) <= NEAR_PT}
    out = []
    for t, r in labels:
        if t in beside and r not in out:
            out.append(r)
    return out


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """wall_top_missing findings, one per detail sheet. `every`: the project's
    pages: the detail and the plans need not all be reviewed."""
    import callouts
    from review_aids import _display_lines
    from rfi_checks import Finding, fingerprint, normalize, page_label

    said, ocr = collections.defaultdict(str), set()
    for c in chunks:
        said[c.page_id] += "\n" + c.text.upper()
        if c.ocr:
            ocr.add(c.page_id)
    rows, reviewed = every or pages, {p.id for p in pages}
    details = [r for r in rows if r.sheet_number and _DEFERS.search(" ".join(said[r.id].split()))]
    site = [r for r in rows if r.discipline in ("civil", "landscape") and r.sheet_kind not in ("detail", "schedule")]
    grading = [r for r in site if _GRADING.search(said[r.id])]
    if not details or not grading or any(r.id in ocr for r in grading):
        return [], []

    def evidence(row, page, rect, quote, role):
        b = rect * page.derotation_matrix
        return {"documentId": row.document_id, "pageNumber": row.page_number,
                "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
                "bbox": {"x": round(b.x0, 2), "y": round(b.y0, 2), "width": round(b.width, 2), "height": round(b.height, 2)},
                "chunkId": None, "quote": quote, "role": role}

    read = {}
    for r in site:
        if not (_WALL.search(said[r.id]) or _GIVEN.search(said[r.id]) or r in grading):
            continue
        page = open_page(r.document_id, r.page_number)
        if page is None:  # it may hold the tops
            return [], [f"Tops of site walls: could not open {page_label(r)}, so they were not checked."]
        read[r.id] = (page, [(t, box) for t, box, _ in _display_lines(page)])
    # A sheet that is in the set twice (8595's L200) gives its tops once.
    given: dict[str, list] = {}
    for r in site:
        if r.id in read:
            tops = [(t, box) for t, box in read[r.id][1] if _GIVEN.search(t.upper())]
            given[page_label(r)] = max(tops, given.get(page_label(r), []), key=len)
    count = sum(map(len, given.values()))

    out = []
    for d in details:
        most = []
        for r in site:
            if r.id not in read:
                continue
            page, lines = read[r.id]
            symbols = [(c["x"], c["y"]) for c in callouts.any_callouts(callouts.display_words(page))
                       if normalize(c["sheet"]) == normalize(d.sheet_number)]
            walls = walls_called_out(lines, symbols)
            if len(walls) > len(most):
                most, plan = walls, r
        if len(most) <= count:
            continue
        # The grading plan that shows some tops, else the first.
        grade = max(grading, key=lambda g: len(given.get(page_label(g), [])))
        if not {d.id, plan.id, grade.id} & reviewed:
            continue
        page = open_page(d.document_id, d.page_number)
        block = page and next((b for b in page.get_text("blocks") if _DEFERS.search(" ".join(b[4].upper().split()))), None)
        if not block:
            continue
        plan_page, grade_page = read[plan.id][0], read[grade.id][0]
        ev = [evidence(plan, plan_page, r, "wall called out here", "finding") for r in most[: MAX_EVIDENCE - 2]]
        ev.append(evidence(d, page, fitz.Rect(block[:4]) * page.rotation_matrix, " ".join(block[4].split()), "context"))
        tops = given.get(page_label(grade), [])
        ev.append(evidence(grade, grade_page, tops[0][1] if tops else grade_page.rect,
                           tops[0][0] if tops else "no top of wall elevation on this sheet", "context"))
        n, g = len(most), page_label(grade)
        shown = f"prints only {count}" if count else "prints none"
        out.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, d.sheet_number, g),
            confidence="medium",
            subject=f"Top of wall elevations missing for site walls on {g}",
            question=(f"{page_label(d)} refers to the grading plan for the top of wall. {page_label(plan)} calls out "
                      f"{n} such wall{'s' if n > 1 else ''}, but {g} {shown}"
                      f"{' (' + ', '.join(t.strip(' +') for t, _ in tops[:3]) + ')' if tops else ''}. "
                      "Please give the top of wall elevation for every wall."),
            evidence=ev,
            facts={"detail": d.sheet_number, "plan": page_label(plan), "gradingPlan": g, "walls": n, "tops": count},
        ))
    return out, []
