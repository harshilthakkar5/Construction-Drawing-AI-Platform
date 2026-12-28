"""Check: a masonry parapet the architect details on a framed roof that structure
never mentions — no model.

Navy tower bidder Q30/Q31: A-522 builds the parapets round the patio and the high
roof of 8" CMU with a bond beam, standing on the metal deck (A1, called out on A-106;
C4, called out on A-105), while the structural plans and sections of those edges
(S-114, S-115, S-314) are steel framing with no masonry on it. The architect's own
A2/A-522 builds the next parapet of metal studs. Block on a deck is a load, a
support and reinforcing, so structure owes it a word.

One finding per detail sheet, and only when:
  * the detail's own title says PARAPET and its drawing names both the masonry and the
    metal deck it stands on (block carried up from a bearing wall is another matter);
  * no structural sheet uses the word parapet outside a typical note or a load table.
OCR text may answer it, never raise it.
"""

from __future__ import annotations

import re

import fitz

from rfi_checks import Finding, _cap, _upper, fingerprint, page_label

CHECK = "parapet_not_structural"

_MASONRY = re.compile(r"\b(?:CMU|CONCRETE MASONRY|BOND BEAM)\b")
_DECK = re.compile(r"\b(?:METAL|MTL|STEEL|ROOF)\.?\s+DECK\b")
_STUDS = re.compile(r"\bSTUDS?\b")
_PARAPET = re.compile(r"\bPARAPETS?\b")
# A typical note or a load table names every parapet and no parapet in particular.
_TYPICAL = re.compile(r"BOND BEAM|REINF|GROUT|PRESSURE|\bWIND\b|SNOW|DRIFT|\bLOADS?\b|AT TOP OF PARAPETS")
_NUMBER = re.compile(r"[A-K]?\d{1,2}")
_PLAN = re.compile(r"\bPLAN\b")
_FRAMING = re.compile(r"\bFRAMING PLAN\b")


def structure_shows(text: str) -> bool:
    """Whether a structural sheet's text speaks of a parapet it draws. Pure."""
    upper = _upper(text)
    return any(not _TYPICAL.search(upper[max(0, m.start() - 160):m.end() + 60]) for m in _PARAPET.finditer(upper))


def parapet_details(lines) -> list[dict]:
    """{number, title, box, text} of every detail titled a parapet: its text is what is
    printed above its title, up to the title above and across to the next one.
    Pure over `review_aids._display_lines`."""
    import review_aids

    level = [(t.strip(), r) for t, r, vertical in lines if not vertical]
    numbers = [(t, r) for t, r in level if _NUMBER.fullmatch(t)]
    titles = []
    for title, box in level:
        h = box.y1 - box.y0
        under = any(-0.8 * h <= r.y0 - box.y1 <= 2 * h and r.x0 < box.x1 and r.x1 > box.x0
                    for t, r in level if review_aids._SCALE.match(t))
        number = min(((box.x0 - r.x1, t, r) for t, r in numbers if 0 <= box.x0 - r.x1 <= 5 * h
                      and r.y0 < box.y1 + 1.5 * h and r.y1 > box.y0 - 0.5 * h), default=None, key=lambda n: n[0])
        if under and number and re.search(r"[A-Za-z]{3,}", title):
            titles.append((number[1], title, box, number[2]))
    out = []
    for number, title, box, bubble in titles:
        if not _PARAPET.search(title.upper()):
            continue
        right = min((b.x0 for _, _, r, b in titles if b.x0 > box.x0 and abs(r.y0 - box.y0) < 3 * (box.y1 - box.y0)),
                    default=float("inf"))
        top = max((r.y1 for _, _, r, b in titles if r.y1 < box.y0 - 5 and b.x0 < right and r.x1 > bubble.x0), default=0.0)
        inside = [(t, r) for t, r in level if top < r.y0 < box.y0 and bubble.x0 - 20 <= r.x0 < right]
        if inside:
            area = fitz.Rect(bubble)
            for _, r in [*inside, (title, box)]:
                area |= r
            out.append({"number": number, "title": " ".join(title.split()), "box": area,
                        "text": _upper("\n".join(t for t, _ in inside))})
    return out


def _level(page) -> tuple[str | None, set[str]]:
    """The floor a plan's own titles name, and the titles' words."""
    import sheet_facts

    titles = sheet_facts.page_titles(page)
    plans = [t for t in titles if _PLAN.search(t.upper())] or titles
    level = next((lv for t in plans if (lv := sheet_facts.level_in(t))), None)
    return level, {w for t in plans for w in re.findall(r"[A-Z]{3,}", t.upper())}


def _box(rect: fitz.Rect, page) -> dict:
    r = fitz.Rect(rect * page.derotation_matrix).normalize()
    return {"x": round(r.x0, 2), "y": round(r.y0, 2), "width": round(r.width, 2), "height": round(r.height, 2)}


def _evidence(row, bbox, quote: str, role: str = "finding") -> dict:
    return {"documentId": row.document_id, "pageNumber": row.page_number, "combinedPageNumber": row.combined_page_number,
            "sheetNumber": row.sheet_number, "bbox": bbox, "chunkId": None, "quote": quote, "role": role}


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """parapet_not_structural findings. `every`: the whole project's pages when
    `pages` is a review's few. (findings, notes)."""
    import detail_map
    import review_aids

    rows = every or pages
    text: dict[str, str] = {}
    for c in chunks:
        text[c.page_id] = text.get(c.page_id, "") + "\n" + c.text
    structural = [p for p in rows if p.discipline == "structural" and p.sheet_number]
    if not structural or any(structure_shows(text.get(p.id, "")) for p in structural):
        return [], []
    texts = [(p.sheet_number, text.get(p.id, "")) for p in rows if p.discipline == "architectural"]
    by_sheet = {p.sheet_number: p for p in rows if p.sheet_number}
    framing = [p for p in structural if _FRAMING.search(_upper(text.get(p.id, "")))]
    wanted = {p.id for p in pages}
    out: list[Finding] = []
    for row in rows:
        said = _upper(text.get(row.id, ""))
        if row.discipline != "architectural" or not row.sheet_number or not (_PARAPET.search(said) and _MASONRY.search(said)):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None:
            continue
        details = parapet_details(review_aids._display_lines(page))
        block = [d for d in details if _MASONRY.search(d["text"]) and _DECK.search(d["text"])]
        studs = [d for d in details if not _MASONRY.search(d["text"]) and _STUDS.search(d["text"])]
        if not block:
            continue
        callers = detail_map.called_from(texts, row.sheet_number)
        # The structural framing plans of the floors these details are called out on.
        shown: list = []
        for sheet in sorted({s for d in block for s in callers.get(d["number"], [])}):
            plan = by_sheet[sheet]
            view = open_page(plan.document_id, plan.page_number)
            level, words = _level(view) if view is not None else (None, set())
            alike = []
            for s in framing if level else []:
                other = open_page(s.document_id, s.page_number)
                if other is not None:
                    theirs, their_words = _level(other)
                    if theirs == level:
                        alike.append((len(words & their_words), s))
            best = max((n for n, _ in alike), default=0)
            shown += [s for n, s in alike if n == best and s not in shown]
        if not {row.id, *(s.id for s in shown)} & wanted:
            continue
        names = " and ".join(f"{d['number']}/{row.sheet_number}" + (f" (called out on {', '.join(callers[d['number']][:3])})"
                                                                     if callers.get(d["number"]) else "") for d in block[:3])
        plans = ", ".join(page_label(s) for s in shown[:3])
        out.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, row.sheet_number),
            confidence="medium",
            subject=f"CMU parapets on {row.sheet_number} are not on the structural drawings",
            question=(f"{names} {'draws the parapet' if len(block) == 1 else 'draw the parapets'} as CMU standing on the metal deck, but no "
                      "structural drawing mentions a parapet beyond typical notes"
                      + (f", {plans} included." if shown else ".")
                      + (f" {studs[0]['number']}/{row.sheet_number} builds its parapet of metal studs instead." if studs else "")
                      + " Is the back-up wall CMU or metal studs, and if it is CMU, how is it supported and reinforced?"),
            evidence=[_evidence(row, _box(d["box"], page), f"{d['number']} {d['title']}: CMU on metal deck") for d in block[:3]]
            + [_evidence(s, None, "framing plan of that level", "context") for s in shown[:3]],
            facts={"details": [f"{d['number']}/{row.sheet_number}" for d in block], "framingPlans": [s.sheet_number for s in shown]},
        ))
    notes: list[str] = []
    return _cap(CHECK, out, notes), notes
