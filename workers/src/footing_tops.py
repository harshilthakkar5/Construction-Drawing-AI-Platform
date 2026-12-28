"""Check: a footing top drawn as high as the slab it carries — no model.

A foundation plan prints its footing tops ("TOF 98'-8\\"") and the slab on grade's
own top ("ELEVATION TOP OF SLAB = 100'-0\\""). A footing sits under the slab, so a
top at or above the highest slab elevation is a slip. Navy tower bidder Q23: S-120
steps a wall footing up to TOF 100'-0", the slab's elevation, where the section it
cuts (D3/S-320) steps it from 98'-8" down to 97'-2".

Pure: pages and chunks in, findings out. Precision over recall:
  * the slab's top must be printed on the same sheet as TOP OF SLAB / T/SLAB;
  * the sheet must print MIN_LOWER footing tops below the slab, and more of them than
    of the odd one, or this set's TOF means something else (a turned-down slab edge);
  * a top over MAX_ABOVE higher than the slab is another datum or another building;
  * OCR text never counts.
Over eight bid sets it fires once, on that footing.
"""

from __future__ import annotations

import re

from rfi_checks import _SHEET_TOKEN, Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint, normalize

CHECK = "footing_top_at_slab"
MIN_LOWER = 2
MAX_ABOVE = 36.0  # inches

_VALUE = r"""(\d{1,3})\s*'\s*-\s*(\d{1,2})(?:\s+(\d{1,2})/(\d{1,2}))?\s*\""""
_FOOTING = re.compile(r"(?<![A-Z0-9/.])(?:T\.?O\.?F\.?|T\.?O\.?\s?FTG\.?|T/\s?FTG\.?|TOP OF FOOTING)"
                      r"(?:\s+(?:EL\.?|ELEV\.?|ELEVATION))?\s*[=:]?\s*" + _VALUE)
_SLAB = re.compile(r"(?<![A-Z0-9/.])(?:T/\s?SLAB|TOP OF (?:CONCRETE )?SLAB)"
                   r"(?:\s+(?:EL\.?|ELEV\.?|ELEVATION))?\s*[=:]?\s*" + _VALUE)

# A section symbol: its number over its sheet, zone lettered too ("D3" over "S-320").
_SYMBOL = re.compile(r"(?m)^[ \t]*[A-Z]?\d{1,2}[ \t]*\n[ \t]*" + _SHEET_TOKEN + r"[ \t]*$")


def _inches(m: re.Match) -> float:
    return int(m[1]) * 12 + int(m[2]) + (int(m[3]) / int(m[4]) if m[3] and int(m[4]) else 0)


def footing_tops_at_slab(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    tops: dict[str, list] = {}
    slabs: dict[str, list] = {}
    refs: dict[str, set[str]] = {}
    for chunk in chunks:
        if chunk.page_id not in by_page or chunk.ocr:
            continue
        upper = _upper(chunk.text)
        for pattern, into in ((_FOOTING, tops), (_SLAB, slabs)):
            for m in pattern.finditer(upper):
                printed = " ".join(chunk.text[m.start(1):m.end()].split())
                into.setdefault(chunk.page_id, []).append((_inches(m), printed, chunk, m))
        refs.setdefault(chunk.page_id, set()).update(normalize(m[1]) for m in _SYMBOL.finditer(upper))
    sheet_of = {normalize(p.sheet_number): p for p in pages if p.sheet_number}

    findings: list[Finding] = []
    for pid, rows in tops.items():
        page = by_page[pid]
        if not page.sheet_number or pid not in slabs:
            continue
        slab = max(slabs[pid], key=lambda r: r[0])
        high = [r for r in rows if slab[0] <= r[0] <= slab[0] + MAX_ABOVE]
        lower = [r for r in rows if r[0] < slab[0]]
        if not high or len(lower) < MIN_LOWER or len(high) >= len(lower):
            continue
        value, printed, chunk, m = high[0]
        evidence = [_evidence(page, chunk, _quote(chunk.text, m.start(), m.end()), term=chunk.text[m.start():m.end()]),
                    _evidence(page, slab[2], _quote(slab[2].text, slab[3].start(), slab[3].end()), role="context",
                              term=slab[2].text[slab[3].start():slab[3].end()])]
        question = (f"{page.sheet_number} gives a top of footing at {printed}, but the top of the slab on that sheet is "
                    f"{slab[1]}, so the footing would be as high as the slab.")
        # The section sheet the plan points to, when it prints footing tops and never this one.
        cut = [p for ref in sorted(refs.get(pid, ())) if (p := sheet_of.get(ref)) and p.id != pid and tops.get(p.id)
               and all(abs(r[0] - value) >= 1 for r in tops[p.id])]
        if cut:
            detail = max(cut, key=lambda p: len(tops[p.id]))
            values = sorted({r[0]: r[1] for r in tops[detail.id]}.items())
            _, _, dchunk, dm = min(tops[detail.id], key=lambda r: r[0])
            evidence.append(_evidence(detail, dchunk, _quote(dchunk.text, dm.start(), dm.end()),
                                      term=dchunk.text[dm.start():dm.end()]))
            question += (f" The sections on {detail.sheet_number} show footing tops at "
                         f"{' and '.join(v for _, v in values[:3])}.")
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, page.sheet_number, printed),
            confidence="medium",
            subject=f"Top of footing {printed} on {page.sheet_number} is as high as the slab",
            question=question + " Please confirm the top of footing elevation.",
            evidence=evidence,
            facts={"footingTop": printed, "slabTop": slab[1], "sheet": page.sheet_number},
        ))
    notes: list[str] = []
    return _cap(CHECK, findings, notes), notes
