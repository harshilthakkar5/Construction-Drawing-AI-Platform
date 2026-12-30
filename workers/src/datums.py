"""Check: the building's own zero tied to two different site elevations, or to none — no model.

Architectural and structural sheets measure from 100'-0" (or 0'-0"), civil from sea
level, and one note joins them: 9502 A100 and A101 print "CIVIL ELEVATION: 100'-0" =
862.00'". Its P201 prints "ARCHITECTURAL FFE: 0.00' / CIVIL FFE: 862.00'" over a drain
at 97.61' = 859.61', so one of the two is 100 feet out. Every footing, slab and pipe
elevation is set out through that note.

Read: a note equating the two, an ARCH / CIVIL pair of one label, and the finished
floor elevation civil prints ("FFE: 866.50"). Raised:
  * one sheet measuring from both 0'-0" and 100'-0" (P201). Two SHEETS doing so is a
    convention, structural from zero and architectural from 100;
  * one site elevation given two other project elevations;
  * two site elevations for the project's floor, only when each sheet prints one and
    the set holds exactly two: a site with several buildings has several.
OCR text never counts: one misread digit is a new datum.

And NO note at all (`floor_not_tied`): 9359 C1.5 puts the shelter at "FF: 976.00", S100 and
the architectural sheets measure from 100'-0", and no sheet says the two are one floor
(bidder question 5; Addendum 1 added the note). Only when civil prints ONE finished floor;
two are two buildings, or a floor and an existing one.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint, page_label

CHECK = "datum_conflict"
_PROJ = r"""\(?\s*[+±]?\s*(\d{1,3})\s*'\s*-?\s*(\d{1,2})\s*["”]?\s*\)?"""
_SITE = r"""\(?\s*\+?\s*(\d{3,4})(?:(\.\d{1,3})\s*'?|\s*'\s*-\s*(\d{1,2})\s*["”]?)"""
_WORDS = r"""(?:(?:CIVIL|SITE|SURVEY|USGS|NAVD\s*(?:88|29)?|M?SL|DATUM|ELEVATIONS?|ELEV\.?|EL\.?|FFE|OF|:)\s*){0,5}"""
_NOTE = re.compile(_PROJ + r"\s*(?:=|(?:WHICH\s+)?(?:IS\s+)?EQUALS?(?:\s+TO)?)\s*" + _WORDS + _SITE)
_PAIR = re.compile(
    r"""\bARCH(?:ITECTURAL|\.)?\s+(FFE|FF|IE|INV\.?|ELEV?\.?|ELEVATION)\s*[:=]?\s*(\d{1,3}\.\d{1,3})\s*'?\s*"""
    r"""[,;/(]?\s*CIVIL\s+\1\s*[:=]?\s*(\d{3,4}\.\d{1,3})"""
)
_FFE = re.compile(r"""\b(?:FFE|F\.F\.E\.|FINISH(?:ED)?\s+FLOOR\s+ELEV(?:ATION|\.)?)\s*[:=]\s*(\d{3,4}\.\d{1,3})\b""")
# Civil's floor as it labels the building on a plan: "FF: 976.00", "FFLR 994.67".
_CIVIL_FLOOR = re.compile(r"""\b(?:FFE|F\.F\.E\.|FF|F\.F\.|FFLR|FIN(?:ISH(?:ED)?|\.)?\s+FL(?:OO)?R\.?(?:\s+EL(?:EV(?:ATION)?)?\.?)?)\s*[:=]?\s*(\d{3,4}\.\d{1,3})\b""")
_HUNDRED = re.compile(r"""\b100\s*'\s*-?\s*0\s*["”]""")
MIN_HUNDRED = 3                  # architectural and structural sheets measuring from 100'-0"
TOL = 0.05                       # feet: both sides are printed to the hundredth or the inch
SAME_SITE = 10.0                 # two floors of one building's note never sit further apart on one site


def ties(text: str) -> list[tuple[float, float, int, int]]:
    """(project elevation, site elevation, start, end) for every note joining the two, in feet. Pure."""
    upper = _upper(text)
    out = []
    for m in _NOTE.finditer(upper):
        proj = int(m[1]) + int(m[2]) / 12
        site = int(m[3]) + (float(m[4]) if m[4] else int(m[5]) / 12)
        out.append((proj, site, m.start(), m.end()))
    out += [(float(m[2]), float(m[3]), m.start(), m.end()) for m in _PAIR.finditer(upper)]
    # 100'-0" = 100'-0" ties nothing; a project zero is never above the sea level it stands on.
    return [t for t in out if t[1] - t[0] > 1]


def _ft(value: float) -> str:
    return f"{value:.2f}'"


def floor_not_tied(pages: list[Page], chunks: list[Chunk]) -> Finding | None:
    """Civil's one finished floor, and a building measured from 100'-0" that no sheet ties to it."""
    by_page = {p.id: p for p in pages}
    text: dict[str, str] = {}
    for c in chunks:  # OCR text may answer the question, never raise it
        text[c.page_id] = text.get(c.page_id, "") + "\n" + _upper(c.text)
    ours = ("architectural", "structural", "general")
    if any(p.sheet_number and p.discipline in (*ours, "civil") and p.id not in text for p in pages):
        return None  # a sheet with no text read may be the one carrying the note
    floors, hundred = [], {}
    for c in chunks:
        page = by_page.get(c.page_id)
        if page is None or c.ocr or not page.sheet_number:
            continue
        upper = _upper(c.text)
        if page.discipline == "civil":
            floors += [(page, c, m) for m in _CIVIL_FLOOR.finditer(upper)]
        elif page.discipline in ours[:2] and (m := _HUNDRED.search(upper)):
            hundred.setdefault(page.id, (page, c, m))
    values = {float(m[1]) for *_, m in floors}
    if len(values) != 1 or len(hundred) < MIN_HUNDRED or min(values) < 102:
        return None
    printed = re.compile(rf"\b{re.escape(f'{min(values):.2f}'.rstrip('0').rstrip('.'))}(?:\.?0*)?\b")
    for p in pages:
        said = text.get(p.id, "")
        if ties(said) or (p.discipline in ("civil", "landscape") and _HUNDRED.search(said)):
            return None
        if p.discipline in ours and printed.search(said):
            return None
    page_order = lambda r: r[0].combined_page_number or 0
    a = min(floors, key=page_order)
    # A structural sheet is where the footings are set out from.
    b = min(hundred.values(), key=lambda r: (r[0].discipline != "structural", page_order(r)))
    quote = lambda r: _quote(r[1].text, r[2].start(), r[2].end())
    floor = _ft(min(values))
    return Finding(
        check_type=CHECK,
        fingerprint=fingerprint(CHECK, "not tied", floor),
        confidence="medium",
        subject=f"Building's 100'-0\" not tied to civil's finished floor {floor}",
        question=(f"{page_label(a[0])} gives the building's finished floor as {floor}. {page_label(b[0])} and the other building "
                  f"sheets measure from 100'-0\", and no sheet says how the two relate. Please confirm that 100'-0\" equals {floor}."),
        evidence=[_evidence(r[0], r[1], quote(r), term=r[1].text[r[2].start():r[2].end()].split("\n")[0]) for r in (a, b)],
        facts={"values": ["100.00'", floor], "sheets": [page_label(a[0]), page_label(b[0])]},
    )


def datum_conflicts(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    rows, floors = [], []
    for c in chunks:
        page = by_page.get(c.page_id)
        if page is None or c.ocr or not page.sheet_number:
            continue
        rows += [(page, c, *t) for t in ties(c.text)]
        if page.discipline == "civil":
            floors += [(page, c, None, float(m[1]), m.start(), m.end()) for m in _FFE.finditer(_upper(c.text))]

    rows.sort(key=lambda r: (r[0].combined_page_number, r[4]))

    def pair():
        """The first two notes that cannot both be right, or None."""
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                off = abs((a[3] - a[2]) - (b[3] - b[2]))
                if a[0].id == b[0].id and abs(off - 100) <= TOL:
                    return a, b
                if abs(a[3] - b[3]) <= TOL < off and abs(off - 100) > TOL:
                    return a, b
        # The project's floor on civil's sheets: the tie at 100'-0" (or 0'-0") against civil's own FFE.
        floor = [r for r in rows if r[2] in (0, 100)] + floors
        per_sheet: dict[str, set] = {}
        for r in floor:
            per_sheet.setdefault(r[0].id, set()).add(round(r[3], 2))
        values = sorted({v for s in per_sheet.values() for v in s})
        if len(values) == 2 and all(len(s) == 1 for s in per_sheet.values()) and TOL < values[1] - values[0] <= SAME_SITE:
            return tuple(next(r for r in floor if round(r[3], 2) == v) for v in values)
        return None

    notes: list[str] = []
    hit = pair()
    if hit is None:
        loose = floor_not_tied(pages, chunks)
        return ([loose] if loose else []), notes
    a, b = hit
    if a[0].id == b[0].id:  # the sheet that states the floor alone is what a mixed sheet is read against
        other = next((r for r in rows if r[0].id != a[0].id and r[2] in (0, 100)), None)
        if other and abs((other[3] - other[2]) - (a[3] - a[2])) > TOL:
            b = other
        elif other:
            a = other
    a, b = sorted((a, b), key=lambda r: r[0].combined_page_number)
    says = lambda r: (f"{_ft(r[2])} = {_ft(r[3])}" if r[2] is not None else f"a finished floor at {_ft(r[3])}")
    quote = lambda r: _quote(r[1].text, r[4], r[5])
    finding = Finding(
        check_type=CHECK,
        fingerprint=fingerprint(CHECK, *sorted((says(a), says(b)))),
        confidence="medium",
        subject=f"Project elevation tied to the site two ways: {says(a)} on {page_label(a[0])}, {says(b)} on {page_label(b[0])}",
        question=(f"{page_label(a[0])} gives \"{quote(a)}\" and {page_label(b[0])} gives \"{quote(b)}\". "
                  "Both cannot be right. Please confirm which civil elevation the project's floor elevation equals."),
        evidence=[_evidence(r[0], r[1], quote(r), term=r[1].text[r[4]:r[5]].split("\n")[0]) for r in (a, b)],
        facts={"values": [says(a), says(b)], "sheets": [page_label(a[0]), page_label(b[0])]},
    )
    return _cap(CHECK, [finding], notes), notes
