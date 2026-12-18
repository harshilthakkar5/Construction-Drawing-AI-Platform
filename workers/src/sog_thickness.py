"""Check: a slab-on-grade thickness the architectural drawings print that no
structural drawing does — no model. Library CE-06-01 Q01 ("do Architectural and
Structural agree on slab thickness?"), whose trigger is exactly this.

A project often has several slab thicknesses (8027: 4" and 8" at the apparatus
bay), so the check never asks for ONE: it asks whether each thickness an
architectural wall section calls out is one structural uses somewhere.

Pure: pages and chunks in, findings out. Precision over recall:
  * a thickness counts only printed right before the words ("5\" CONCRETE SLAB
    ON GRADE", "4\" THICK SLAB-ON-GRADE"), never as a feet-inch run (3'-8" SLAB …);
  * a note whose line or next line names an exterior or topping slab (STOOP, SIDEWALK, APRON, PAD,
    WALK-IN, TOPPING, EXISTING …) is another slab and is skipped;
  * structural must print at least one thickness itself, and the architectural one
    must differ from every structural one by MIN_DIFF_IN; OCR text never counts.
Measured over five bid sets (~640 sheets): every architectural thickness is a
structural one (8027 4"/8"), so it fires nowhere; its positive case is a test.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _upper, fingerprint

CHECK = "slab_thickness_conflict"
MIN_DIFF_IN = 1.0
_SOG = re.compile(
    r"""(?<!['\d])(?<!'\s)(?<!'-)(?<!'\s-\s)\b(\d{1,2}(?:\s+1/2)?)\s*"\s*(?:THICK\s+|THK\.?\s+)?"""
    r"""(?:CONC(?:RETE|\.)?\s+)?SLAB[\s-]+ON[\s-]+GRADE\b"""
)
_OTHER_SLAB = re.compile(r"\b(?:STOOP|SIDEWALKS?|WALKS?|APRON|PADS?|WALK-IN|TOPPING|EXIST(?:ING|\.)?|\(E\)|"
                         r"PORCH|PATIO|PAVING|DRIVE|DUMPSTER|ENCLOSURE|EXTERIOR|CANOPY|SITE)\b")


def inches(text: str) -> float:
    """"4" → 4, "5 1/2" → 5.5. Pure; `text` is a _SOG group."""
    whole, _, half = text.partition(" ")
    return int(whole) + (0.5 if half else 0)


def thicknesses(text: str) -> list[tuple[float, str, int, int]]:
    """(inches, printed, start, end) for each slab-on-grade
    thickness of a building slab (no exterior or topping word on its line or the next). Pure."""
    upper = _upper(text)
    out = []
    for m in _SOG.finditer(upper):
        value = inches(m[1])
        if not 3 <= value <= 12:
            continue
        # The note's own line and the next: a callout continues one line down, and
        # anything further is another label in the drawing's reading order.
        start = upper.rfind("\n", 0, m.start()) + 1
        lines = upper[start:].split("\n")
        if _OTHER_SLAB.search(" ".join(lines[:2])):
            continue
        out.append((value, f'{" ".join(m[1].split())}"', m.start(), m.end()))
    return out


def slab_thickness_conflicts(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    seen: dict[str, dict[float, list]] = {"architectural": {}, "structural": {}}
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None or page.discipline not in seen or chunk.ocr:
            continue
        for value, printed, start, end in thicknesses(chunk.text):
            quote = " ".join(chunk.text[max(0, start - 40):end + 40].split())
            seen[page.discipline].setdefault(value, []).append((page, chunk, printed, quote))

    findings: list[Finding] = []
    notes: list[str] = []
    struct = seen["structural"]
    if not struct:
        return findings, notes
    for value, rows in sorted(seen["architectural"].items()):
        if any(abs(value - s) < MIN_DIFF_IN for s in struct):
            continue
        page, chunk, printed, quote = rows[0]
        s_value = min(struct, key=lambda s: abs(s - value))
        s_page, s_chunk, s_printed, s_quote = struct[s_value][0]
        theirs = ", ".join(struct[s][0][2] for s in sorted(struct))
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, printed),
            confidence="medium",
            subject=f"Slab on grade {printed} on {page.sheet_number}; structural gives {theirs}",
            question=(
                f"{page.sheet_number} shows a {printed} slab on grade (\"{quote}\"), but the structural drawings give "
                f"the slab on grade as {theirs} (\"{s_quote}\" on {s_page.sheet_number}). Please confirm the slab "
                f"thickness in this area."
            ),
            evidence=[_evidence(page, chunk, quote, term=printed), _evidence(s_page, s_chunk, s_quote, term=s_printed)],
            facts={"thickness": printed, "structural": theirs, "sheets": [page.sheet_number, s_page.sheet_number]},
        ))
    return _cap(CHECK, findings, notes), notes
