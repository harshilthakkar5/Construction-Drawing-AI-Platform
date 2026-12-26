"""Check: two disciplines' notes each send the reader to the other for one value.

Warner Park (Madison 9502): S200 prints "SEE ARCH FOR LEDGE ELEVATIONS, TYP"
and A400 "CONCRETE LEDGE - SEE STRUCTURAL FOR ELEVATIONS". Each drawing hands
the ledge elevation to the other, so neither says which one governs. (The paid
element review raised this; schedule_plan_loop only sees a schedule and a plan.)

Pure: pages and chunks in, findings out. Precision over recall:
  * a pointer names a DISCIPLINE ("SEE ARCH", "REFER TO STRUCTURAL DWGS",
    "PER CIVIL") — "SEE PLAN" or "SEE 5/S-501" is another check's;
  * only between two disciplines that point at EACH OTHER, never at their own;
  * the two notes must share a VALUE word (elevation, size, location …, FIELD)
    AND an element word (LEDGE): "EQUIPMENT SUPPORT FRAME; SEE STRUCTURAL" and
    "HOSE REEL SUPPORT, SEE ARCH" share words but name no value, and are not one.
Measured over ten local sets (~1,900 sheets): it fires once, on that ledge.
"""

from __future__ import annotations

import re
from collections import defaultdict

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, fingerprint

CHECK = "deferral_loop"
_TO = {"ARCH": "architectural", "STRUCT": "structural", "CIVIL": "civil", "MECH": "mechanical",
       "ELEC": "electrical", "PLUMB": "plumbing", "LANDSCAPE": "landscape"}
_POINTER = re.compile(r"\b(?:SEE|REFER\s+TO|PER|COORD(?:INATE)?\s+W(?:ITH|/))\s+"
                      r"(ARCH|STRUCT|CIVIL|MECH|ELEC|PLUMB|LANDSCAPE)[A-Z'.]*(?:\s+(?:DWGS|DRAWINGS|PLANS|SHEETS)\b)?")
_AFTER = re.compile(r"\s*FOR\s+([A-Z][A-Z/&'\s-]*)")
FIELD = {"ELEVATION", "HEIGHT", "DIMENSION", "LOCATION", "SIZE", "SIZING", "THICKNESS", "EXTENT", "WIDTH",
         "DEPTH", "SLOPE", "LAYOUT", "SPACING"}
_STOP = set("TYP TYPICAL THE AND OF AT IN ON ALL ANY WITH OR FOR NOT SHOWN WHERE EXACT ADDITIONAL "
            "INFORMATION MORE DETAIL DETAILS REQUIREMENTS REQ".split())


def _stem(word: str) -> str:
    if word.endswith("IONS") and len(word) >= 8:
        return word[:-1]
    if word.endswith("S") and len(word) >= 5:
        return word[:-1]
    return word


def _words(upper: str, m: re.Match) -> tuple[set[str], set[str], int, int]:
    """(value words, element words, clause start, clause end) of one pointer:
    up to 5 words after its FOR and 4 before it, back to punctuation or a number."""
    after = _AFTER.match(upper, m.end())
    tail = re.split(r"\bSEE\b|\s-\s|[.,;:()]|\d", after[1])[0] if after else ""
    head = re.split(r"[.,;:()]|\d", upper[max(0, m.start() - 60):m.start()])[-1]
    words = {_stem(w) for w in re.findall(r"[A-Z]{3,}", head)[-4:] + re.findall(r"[A-Z]{3,}", tail)[:5]} - _STOP
    end = m.end()  # the quote ends at the value it asks for ("… FOR LEDGE ELEVATIONS"), not the next note
    for w in re.finditer(r"[A-Z]{3,}", tail):
        if _stem(w[0]) in FIELD:
            end = after.start(1) + w.end()
    start = m.start() - len(head)
    while start < m.start() and not upper[start].isalpha():
        start += 1
    return words & FIELD, words - FIELD, start, end


def deferral_loops(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    notes_by: dict[tuple[str, str], list] = defaultdict(list)  # (from, to) -> notes
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None or not page.discipline:
            continue
        upper = chunk.text.upper()
        for m in _POINTER.finditer(upper):
            to = _TO[m[1]]
            if to == page.discipline:
                continue
            values, elements, start, end = _words(upper, m)
            if values and elements:
                notes_by[(page.discipline, to)].append((page, chunk, values, elements, start, end))

    found: dict[str, Finding] = {}
    for (a, b), mine in sorted(notes_by.items()):
        if a > b:
            continue
        for p1, c1, v1, e1, s1, t1 in mine:
            for p2, c2, v2, e2, s2, t2 in notes_by.get((b, a), ()):
                values, elements = sorted(v1 & v2), sorted(e1 & e2)
                if not values or not elements:
                    continue
                topic = f"{' '.join(elements)} {' '.join(values)}".lower()
                key = fingerprint(CHECK, a, b, topic)
                q1, q2 = " ".join(c1.text[s1:t1].split()), " ".join(c2.text[s2:t2].split())
                if key in found:  # the same pair seen on more sheets: more evidence, one finding
                    have = {e["sheetNumber"] for e in found[key].evidence}
                    for page, chunk, quote in ((p1, c1, q1), (p2, c2, q2)):
                        if page.sheet_number not in have and len(found[key].evidence) < 4:
                            found[key].evidence.append(_evidence(page, chunk, quote))
                    continue
                found[key] = Finding(
                    check_type=CHECK,
                    fingerprint=key,
                    confidence="medium",
                    subject=f"{topic.capitalize()}: {p1.sheet_number} and {p2.sheet_number} each refer to the other",
                    question=(
                        f"{p1.sheet_number} says \"{q1}\" and {p2.sheet_number} says \"{q2}\": each drawing sends the "
                        f"reader to the other for the {topic}. Please confirm which drawing governs and give the "
                        f"{topic} there."
                    ),
                    evidence=[_evidence(p1, c1, q1), _evidence(p2, c2, q2)],
                    facts={"topic": topic, "disciplines": [a, b], "sheets": [p1.sheet_number, p2.sheet_number]},
                )
    notes: list[str] = []
    return _cap(CHECK, list(found.values()), notes), notes
