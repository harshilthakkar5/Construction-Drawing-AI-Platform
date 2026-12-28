"""Check: a glazed opening in a brick wall wider than any lintel structure schedules — no model.

Navy tower bidder Q53: A-201 and A-202 carry the brick over curtain walls up to
43'-8 1/2" long (A-604), S-512's lintels stop at 12'-0", and no structural drawing
says a word about brick over glazing (the answer: lintels added by amendment).
Madison 9361 shows what is owed: "TYP AT BRICK OVER GLAZING" with its own detail.

Low confidence, and only when:
  * an architectural sheet titled for curtain wall or storefront types gives the width: the
    longest dimension printed centred over the type's tag;
  * a structural lintel schedule or note gives openings as a range, and its largest is smaller;
  * an exterior elevation names both the brick and the curtain wall or storefront;
  * no structural sheet mentions a curtain wall, storefront or glazing.
OCR text may answer it, never raise it.
"""

from __future__ import annotations

import re

import fitz

from rfi_checks import Finding, _cap, _evidence, _quote, _upper, fingerprint, page_label

CHECK = "opening_wider_than_lintels"

_GLAZED = re.compile(r"\bCURTAIN\s?WALLS?\b|\bSTORE\s?FRONTS?\b|\bGLAZING\b")
_TYPES = re.compile(r"\b(?:CURTAIN\s?WALL|STORE\s?FRONT)S?\s+(?:FRAME\s+)?(?:TYPES?|ELEVATIONS?|SCHEDULE)\b")
_TAG = re.compile(r"(?:CW|SF|CWT|SFT)-?\d{1,2}[A-Z]?")
_BRICK = re.compile(r"\b(?:FACE\s+BRICK|BRICK\s+VENEER|BRICK)\b")
_ELEVATION = re.compile(r"\bELEVATIONS?\s*[-–]\s*(?:NORTH|SOUTH|EAST|WEST)\b|\b(?:NORTH|SOUTH|EAST|WEST|EXTERIOR|BUILDING|BLDG)\s+ELEVATIONS?\b")
_LENGTH = r"(\d{1,2})\s*'\s*-?\s*(\d{1,2})(?:\s+\d/\d{1,2})?\s*\""
_RANGE = re.compile(rf"{_LENGTH}\s*(?:TO|THRU|-|–|<\s*L\s*<)\s*<?\s*{_LENGTH}")
_FEET = re.compile(rf"\s*{_LENGTH}\s*")
OFF_CENTRE = 0.1  # of the length


def largest_lintel(text: str) -> tuple[int, re.Match] | None:
    """(inches, match) of the widest opening a lintel schedule's ranges reach. Pure."""
    upper = _upper(text)
    if "LINTEL" not in upper:
        return None
    return max(((int(m[3]) * 12 + int(m[4]), m) for m in _RANGE.finditer(upper)), default=None, key=lambda r: r[0])


def type_widths(lines, ppf: float) -> dict[str, tuple[int, str, fitz.Rect]]:
    """tag → (inches, as printed, tag's box): the longest length centred over the tag and
    nearer to it than to a tag below. Pure over `review_aids._display_lines`."""
    level = [(_upper(t).strip(), r) for t, r, vertical in lines if not vertical]
    tags = [(t, r) for t, r in level if _TAG.fullmatch(t)]
    out: dict[str, tuple[int, str, fitz.Rect]] = {}
    for tag, box in tags:
        cx = (box.x0 + box.x1) / 2
        ceiling = max((r.y1 for _, r in tags if r.y1 < box.y0 - 5), default=0.0)
        for text, r in level:
            m = _FEET.fullmatch(text)
            if not m or not ceiling < r.y0 < box.y0:
                continue
            inches = int(m[1]) * 12 + int(m[2])
            if abs((r.x0 + r.x1) / 2 - cx) <= OFF_CENTRE * inches / 12 * ppf and inches > out.get(tag, (0,))[0]:
                out[tag] = (inches, " ".join(text.split()), box)
    return out


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """opening_wider_than_lintels findings. `every`: the whole project's pages when
    `pages` is a review's few. (findings, notes)."""
    import plan_match
    import review_aids

    rows = every or pages
    by_id = {p.id: p for p in rows if p.sheet_number}
    lintels, types, elevations = [], {}, {}
    said: dict[str, str] = {}
    for c in chunks:
        row = by_id.get(c.page_id)
        if row is None:
            continue
        upper = _upper(c.text)
        if row.discipline == "structural":
            if _GLAZED.search(upper):
                return [], []
            if not c.ocr and (found := largest_lintel(c.text)):
                lintels.append((found[0], row, c, found[1]))
        elif row.discipline == "architectural" and not c.ocr:
            said[row.id] = said.get(row.id, "") + "\n" + upper
    if not lintels:
        return [], []
    for i, text in said.items():
        if _TYPES.search(text):
            types[i] = by_id[i]
        if _ELEVATION.search(text) and _BRICK.search(text) and _GLAZED.search(text):
            elevations[i] = by_id[i]
    most, lrow, lchunk, lm = max(lintels, key=lambda r: r[0])
    wide = []
    for row in types.values() if elevations else []:
        page = open_page(row.document_id, row.page_number)
        if page is None:
            continue
        scales = plan_match.page_scales(page)
        if scales:
            found = type_widths(review_aids._display_lines(page), min(scales))
            wide += [(w, tag, printed, box, row, page) for tag, (w, printed, box) in found.items() if w > most]
    if not wide or not ({lrow.id, *elevations, *(w[4].id for w in wide)} & {p.id for p in pages}):
        return [], []
    wide.sort(key=lambda w: (-w[0], w[1]))
    limit = f"{most // 12}'-{most % 12}\""
    sheets = sorted(elevations.values(), key=lambda p: p.combined_page_number or 0)
    evidence = []
    for _, tag, printed, box, row, page in wide[:2]:
        r = fitz.Rect(box * page.derotation_matrix).normalize()
        evidence.append({"documentId": row.document_id, "pageNumber": row.page_number, "combinedPageNumber": row.combined_page_number,
                         "sheetNumber": row.sheet_number, "chunkId": None, "quote": f"{tag}: {printed} wide", "role": "finding",
                         "bbox": {"x": round(r.x0, 2), "y": round(r.y0, 2), "width": round(r.width, 2), "height": round(r.height, 2)}})
    evidence.append(_evidence(lrow, lchunk, _quote(lchunk.text, lm.start(), lm.end()), term=lchunk.text[lm.start():lm.end()]))
    for p in sheets[:2]:
        c, m = next((c, m) for c in chunks if c.page_id == p.id and (m := _BRICK.search(_upper(c.text))))
        evidence.append(_evidence(p, c, _quote(c.text, m.start(), m.end()), role="context", term=c.text[m.start():m.end()]))
    listed = ", ".join(f"{tag} ({printed})" for _, tag, printed, *_ in wide[:4])
    out = [Finding(
        check_type=CHECK,
        fingerprint=fingerprint(CHECK, *sorted(w[1] for w in wide)),
        confidence="low",
        subject=f"Brick support over glazed openings wider than the lintel schedule ({', '.join(w[1] for w in wide[:4])})"[:120],
        question=(f"{page_label(wide[0][4])} gives glazed openings {listed}, wider than the {limit} the lintels on {page_label(lrow)} "
                  f"reach, and no structural drawing mentions a curtain wall or storefront. {' and '.join(page_label(p) for p in sheets[:2])} "
                  f"{'draws' if len(sheets) == 1 else 'draw'} the exterior walls in brick. What supports the brick where it runs over these openings?"),
        evidence=evidence,
        facts={"openings": [w[1] for w in wide], "largestLintel": limit},
    )]
    notes: list[str] = []
    return _cap(CHECK, out, notes), notes
