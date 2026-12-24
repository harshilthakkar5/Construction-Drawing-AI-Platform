"""Check: a stair the drawings leave open, read from their text — no model.

Two readings, both from Madison 9358 (Bartillon):
  * concrete steps whose construction is not in the set. AS1.2 notes "CAST IN
    PLACE CONCRETE STEPS - SEE CIVIL" and no civil sheet mentions stairs or steps.
    A note that points nowhere is raised only when no structural or civil sheet does;
  * a flight whose risers do not add up. A3.5 section 4 prints "16 RISERS @ 7\\" =
    9' - 7\\"", which is 9'-4", as section 3 of the same stair has it.

Pan and precast stairs are the stair supplier's to detail. A discipline with a
sheet whose text could not be read is never said to be silent.
"""

from __future__ import annotations

import re
from collections import defaultdict

from pit_depths import _LEN, inches
from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint, normalize, page_label

CHECK = "stair_gap"
_STEPS = re.compile(r"\b((?:CAST[\s-]+IN[\s-]+PLACE|C\.?I\.?P\.?)\s+)?CONC(?:RETE|\.)?\s+(?:STAIRS?|STEPS)\b")
_SEE = re.compile(r"\W{1,6}(?:SEE|REFER\s+TO|PER)\s+(CIVIL|STRUCT|ARCH|LANDSCAPE)")
_OF = {"CIVIL": "civil", "STRUCT": "structural", "ARCH": "architectural", "LANDSCAPE": "landscape"}
_MENTION = re.compile(r"\bSTAIR(?:S|WAY|WAYS)?\b|\bSTEPS\b|\bSTOOPS?\b|\bRISERS\b")
_SUPPLIED = re.compile(r"\bPANS?\b|\bPRECAST\b|\bMETAL\b|\bSTEEL\b")
_FLIGHT = re.compile(r"\(?(\d{1,2})\)?\s*(RISERS|TREADS)\s*(?:@|AT)\s*" + _LEN + r"\s*(?:EACH\s*)?=\s*" + _LEN)
MIN_CHARS = 400                 # less text than this and the sheet was not really read
ROUND_IN = 1 / 8                # a riser printed to the nearest quarter inch


def flights(text: str) -> list[tuple[int, str, float, float, int, int]]:
    """(count, RISERS|TREADS, inches each, inches in all, start, end) of every
    flight whose product is not its total. Pure."""
    out = []
    for m in _FLIGHT.finditer(_upper(text)):
        n, each, total = int(m[1]), inches(m[3]), inches(m[4])
        if abs(n * each - total) > n * ROUND_IN:
            out.append((n, m[2], each, total, m.start(), m.end()))
    return out


def stair_gaps(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    from pier_geometry import fmt_inches

    by_page = {p.id: p for p in pages}
    said: dict[str, str] = defaultdict(str)
    for c in chunks:
        said[c.page_id] += "\n" + _upper(c.text)

    def silent(disciplines) -> bool:
        """Whether those sheets were all read and none mentions a stair."""
        texts = [said[p.id] for p in pages if p.discipline in disciplines]
        return bool(texts) and all(len(t) >= MIN_CHARS and not _MENTION.search(t) for t in texts)

    findings: list[Finding] = []
    notes: list[str] = []
    seen: set[str] = set()
    sums: dict[str, list] = defaultdict(list)
    for c in chunks:
        page = by_page.get(c.page_id)
        if page is None or c.ocr:
            continue
        for flight in flights(c.text):
            sums[page.id].append((c, *flight))
        upper = _upper(c.text)
        for m in _STEPS.finditer(upper):
            see = _SEE.match(upper, m.end())
            where = (_OF[see[1]],) if see else ("civil", "structural")
            if page.id in seen or page.discipline in where or not silent(where):
                continue
            if not m[1] and _SUPPLIED.search(said[page.id]):
                continue  # "CONCRETE STEPS" in a steel pan
            seen.add(page.id)
            quote = _quote(c.text, m.start(), see.end() if see else m.end())
            sheets = " or ".join(where)
            sent = f" and leaves their construction to the {sheets} drawings, but no" if see else ", but no"
            findings.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, "steps", normalize(page.sheet_number or str(page.combined_page_number))),
                confidence="medium",
                subject=f"Concrete steps on {page_label(page)} have no detail in the set",
                question=(f"{page_label(page)} calls for cast-in-place concrete steps (\"{quote}\")"
                          f"{sent} {sheets} sheet in the set mentions stairs or steps. Please provide the "
                          "section through the steps, with their thickness, base and foundation."),
                evidence=[_evidence(page, c, quote, term=c.text[m.start():m.end()])],
                facts={"sheet": page_label(page), "sentTo": sheets},
            ))
    for page_id, rows in sums.items():
        page, told, evidence = by_page[page_id], [], []
        for c, n, what, each, total, start, end in rows:
            told.append(f"\"{_quote(c.text, start, end)}\" ({n} x {each:g}\" is {fmt_inches(n * each)})")
            evidence.append(_evidence(page, c, _quote(c.text, start, end), term=c.text[start:end]))
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, "sum", normalize(page.sheet_number or str(page.combined_page_number))),
            confidence="medium",
            subject=f"Stair risers on {page_label(page)} do not add up to the height given"
                    if all(r[2] == "RISERS" for r in rows) else f"Stair flight on {page_label(page)} does not add up",
            question=(f"{page_label(page)} gives {' and '.join(told[:3])}. "
                      "Please confirm the riser height and count, and the landing elevation."),
            evidence=evidence[:5],
            facts={"sheet": page_label(page), "flights": len(rows)},
        ))
    return _cap(CHECK, findings, notes), notes
