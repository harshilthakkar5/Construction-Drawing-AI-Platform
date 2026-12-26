"""Check: a structural detail that leaves a size to a schedule the set does not have — no model.

Madison 8981: S-541's base plates, stiffeners and anchor rods read "(SEE COLUMN SCHEDULE)"
eleven times and no sheet has a column schedule; S-501's strip footing reinforcing reads
"(SEE SCHEDULE)", and the engineer added the strip footing schedule by Addendum 2.

Only concrete and structural elements, on structural sheets. A mark legend's sample
("CONCRETE PIER MARK, REFER TO CONCRETE PIER SCHEDULE", 9361 and 9782) says nothing: the
plan may draw no such mark. Any other line naming the element beside SCHEDULE answers it,
a sheet index entry and OCR text included. Silent unless the sheet index is in the set and
every structural sheet it lists was uploaded and read. Pure: pages and chunks in, findings out.
"""

from __future__ import annotations

import re
from collections import defaultdict

from rfi_checks import (Chunk, Finding, Page, _cap, _evidence, _one_per_page_first, _quote, _upper, _where,
                        fingerprint, normalize, page_label, sheet_index, signature)

CHECK = "schedule_missing"
# element -> (its words in a pointer, the words of a schedule that would hold it)
_ELEMENTS = {
    "column": (r"COL(?:UMN)?S?", r"COL(?:UMN)?S?"),
    "footing": (r"(?:FOOTING|FTG)S?|FOUNDATIONS?", r"FOOTING|FTG|FOUNDATION"),
    "pier": (r"(?:PIER|CAISSON|PEDESTAL)S?", r"PIER|CAISSON|PEDESTAL|FOUNDATION"),
    "pile": (r"PILES?", r"PILE|FOUNDATION"),
    "beam": (r"BEAMS?", r"BEAM"),
    "wall": (r"WALLS?", r"WALL|CMU|MASONRY"),
    "lintel": (r"LINTELS?", r"LINTEL"),
}
_ANY = "|".join(words for words, _ in _ELEMENTS.values())
_NAMED = re.compile(rf"\b(?:SEE|PER|REFER\s+TO)\s+(?:THE\s+)?((?:[A-Z]+\s+){{0,2}}(?:{_ANY}))\s+SCHED(?:ULE)?S?\b")
# "CONTINUOUS STRIP FOOTING REINFORCING (SEE SCHEDULE)": the element is said just before. Footings
# only: a beam, wall or lintel detail's "SEE SCHEDULE" lies beside words of its neighbours.
_BARE = re.compile(r"\(\s*(?:SEE|REFER\s+TO)\s+SCHEDULE\s*\)")
_BARE_NEAR = 60
_LEGEND_MARK = re.compile(r"\bMARKS?\b[^A-Z]*$")
_HEADING = re.compile(r"\bSCHED(?:ULE)?S?\b")
_POINTS = re.compile(r"\b(?:SEE|PER|REFER\s+TO|TO|IN|AND|FROM)\s+[^\n]*$")
MIN_CHARS = 400                 # less text than this and the sheet was not really read


def missing_schedules(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    index = sheet_index(pages, chunks)
    structural = {p.id: p for p in pages if p.discipline == "structural"}
    if not index or not structural:
        return [], []
    said: dict[str, str] = defaultdict(str)
    for c in chunks:
        said[c.page_id] += "\n" + _upper(c.text)
    known = {normalize(n) for p in pages for n in (p.sheet_number, *(p.region_text or "").split()) if n}
    # An index page's other text holds tokens like "S1"; a sheet has as many digits as the set's own,
    # and may be listed without its package suffix (S4010 for S4010-1).
    shapes = {s[:2] for p in structural.values() if p.sheet_number and (s := signature(normalize(p.sheet_number)))}
    if any(signature(ref) and signature(ref)[:2] in shapes and not any(k.startswith(ref) for k in known) for ref in index):
        return [], []  # part of the structural set was not uploaded
    if any(len(said[i]) < MIN_CHARS for i in structural):
        return [], []  # a schedule may be drawn as a picture

    def scheduled(words: str) -> bool:
        """A line of any sheet names the element beside SCHEDULE and is no pointer."""
        for text in said.values():
            for m in _HEADING.finditer(text):
                a, b = text.rfind("\n", 0, m.start()) + 1, text.find("\n", m.end())
                line = text[a : b if b != -1 else len(text)]
                before = text[max(0, a - 40) : m.start()]
                if not _POINTS.search(before.replace("\n", " ")) and re.search(rf"\b(?:{words})S?\b", line):
                    return True
        return False

    hits: dict[str, list] = defaultdict(list)
    for c in chunks:
        page = structural.get(c.page_id)
        if page is None or c.ocr:
            continue
        upper = _upper(c.text)
        for m in _NAMED.finditer(upper):
            if _LEGEND_MARK.search(upper[max(0, m.start() - 12) : m.start()]):
                continue
            last = m[1].split()[-1]
            element = next(e for e, (words, _) in _ELEMENTS.items() if re.fullmatch(words, last))
            hits[element].append((page, c, m.start(), m.end()))
        for m in _BARE.finditer(upper):
            if re.search(r"\bFOOTING REINF", upper[max(0, m.start() - _BARE_NEAR) : m.start()]):
                hits["footing"].append((page, c, m.start(), m.end()))
    findings: list[Finding] = []
    for element, found in sorted(hits.items()):
        if scheduled(_ELEMENTS[element][1]):
            continue
        evidence = _one_per_page_first([_evidence(p, c, _quote(c.text, a, b), term=c.text[a:b]) for p, c, a, b in found])
        where = _where(evidence)
        times = f" ({len(found)} places)" if len(found) > 1 else ""
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, element),
            confidence="medium",
            subject=f"No {element} schedule in the set, but {where} refers to one"[:120],
            question=(f"{where} leaves {element} information to a schedule: \"{evidence[0]['quote']}\"{times}. No sheet in the set "
                      f"has a {element} schedule, and the sheet index lists none. Please provide the {element} schedule, or give "
                      "these sizes on the details."),
            evidence=evidence,
            facts={"element": element, "shownOn": where, "places": len(found)},
        ))
    notes: list[str] = []
    return _cap(CHECK, findings, notes), notes
