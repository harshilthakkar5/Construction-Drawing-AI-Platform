"""Checks: a concrete pit or tank detailed off the structural sheets — no model.

An architect or civil engineer details a small below-grade structure on their own
sheet and the structural set never mentions it. Madison 7528 AS-003 draws a fire test
pit with its walls, slabs and bars ("12\" THICK WALL #6@6\"") and then says "DESIGN OF
CONCRETE FIRE TEST PIT STRUCTURE DELEGATED TO CONTRACTOR". Bidders asked whether they
must design it (Addendum 3 removed the note) and what goes under its slab (Addendum 3:
a 6" base course).

  * design_delegated_drawn: a note hands a concrete item's design to the contractor and
    the same detail gives its thickness, bars and spacing. On any sheet; a supplier's own product
    (precast, stairs, metal framing) is not read.
  * pit_base_missing: a detail titled PIT, TANK, VAULT or CISTERN on a sheet that is not
    structural gives the slab's thickness and bars, and the sheet never says what is
    under it. Silent when any structural sheet names the pit.
OCR text may answer, never raise. Pure: pages and chunks in, findings out.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint, page_label

DELEGATED = "design_delegated_drawn"
BASE = "pit_base_missing"
SAME_DETAIL_PT = 400.0  # a note and the callouts of one detail

_BY = r"(?:TO|BY)\s+(?:THE\s+)?(?:GENERAL\s+)?CONTRACTOR\b"
_NOTE = re.compile(
    rf"\bDESIGN\s+OF\s+(?:THE\s+)?([A-Z][A-Z\s/-]{{3,60}}?)\s+(?:(?:IS|SHALL\s+BE|TO\s+BE)\s+)?DELEGATED\s+{_BY}"
    rf"|\b([A-Z][A-Z\s/-]{{3,60}}?)\s+(?:IS|SHALL\s+BE|TO\s+BE)\s+DESIGNED\s+{_BY}")
_CONCRETE = re.compile(r"\b(?:CONCRETE|PITS?|FOOTINGS?|FOUNDATIONS?|SLABS?|PILES?|PIERS?|VAULTS?|RETAINING)\b")
_SUPPLIED = re.compile(r"\b(?:PRECAST|STAIRS?|FRAMING|TRUSS\w*|JOISTS?|CONNECTIONS?|FORMWORK|SHORING|MIX)\b")
_BARS = re.compile(r"#\s?\d{1,2}(?:\s+BARS?)?\s*@\s*\d{1,2}|#\s?\d{1,2}(?:\s+BARS?)?\s*(?:@|AT)?\s*\d{1,2}\s*[\"”]\s*O\.?\s?C")
_THICK = re.compile(r"\d\s*[\"”]\s*(?:THICK|THK)\b")
_PIT = re.compile(r"(?m)^[ \t]*(?:[A-Z]{0,2}\d{1,2}[ \t]+)?((?:[A-Z]+[ \t]+){0,4}(?:PIT|TANK|VAULT|CISTERN))(?:[ \t]+(?:SECTION|DETAIL)S?)?[ \t]*$")
_NOT_PIT = re.compile(r"\b(?:PLANTING|TREE|PLANT|SEE|REFER|TO|OF|IN|AT|FUEL|WATER|EXPANSION|SEPTIC|STORAGE|PRECAST)\b")
_UNDER = re.compile(r"\b(?:FILL|BACKFILL|BASE\s+COURSE|AGGREGATE|GRAVEL|GRANULAR|STONE|SUB-?\s?GRADE|SUB-?\s?BASE|MUD\s+(?:SLAB|MAT)|UNDISTURBED|COMPACTED)\b")


def _gap(a: dict | None, b: dict | None) -> float:
    """Points between two chunk boxes; far when either has none."""
    if not a or not b:
        return float("inf")
    dx = max(a["x"] - b["x"] - b["width"], b["x"] - a["x"] - a["width"], 0)
    dy = max(a["y"] - b["y"] - b["height"], b["y"] - a["y"] - a["height"], 0)
    return (dx * dx + dy * dy) ** 0.5


def _callouts(chunks: list[Chunk], at: Chunk, *needed: re.Pattern) -> list[tuple[Chunk, re.Match]]:
    """The callouts of `at`'s detail on its page that hold every pattern, nearest first."""
    near = sorted((_gap(at.bbox, c.bbox), i, c) for i, c in enumerate(chunks) if c.page_id == at.page_id and not c.ocr)
    return [(c, needed[0].search(_upper(c.text))) for gap, _, c in near
            if gap <= SAME_DETAIL_PT and all(p.search(_upper(c.text)) for p in needed)]


def delegated_and_drawn(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    findings: dict[str, Finding] = {}
    notes: list[str] = []
    for c in chunks:
        page = by_page.get(c.page_id)
        if page is None or c.ocr or not page.sheet_number:
            continue
        for m in _NOTE.finditer(_upper(c.text)):
            item = " ".join((m[1] or m[2]).split())
            if not _CONCRETE.search(item) or _SUPPLIED.search(item):
                continue
            drawn = _callouts(chunks, c, _BARS, _THICK)
            key = fingerprint(DELEGATED, page.sheet_number, item)
            if not drawn or key in findings:
                continue
            bars, b = drawn[0]
            given = _quote(bars.text, b.start(), b.end())
            findings[key] = Finding(
                check_type=DELEGATED, fingerprint=key, confidence="medium",
                subject=f"Design left to the contractor but drawn: {item.lower()} ({page_label(page)})"[:120],
                question=(f"{page_label(page)} notes \"{_quote(c.text, m.start(), m.end())}\", but the same detail already gives its "
                          f"thickness and reinforcing (\"{given}\"). Please confirm whether the contractor must design the {item.lower()} "
                          "or build it as drawn, and remove whichever does not apply."),
                evidence=[_evidence(page, c, _quote(c.text, m.start(), m.end()), term=c.text[m.start():m.end()].split("\n")[0]),
                          _evidence(page, bars, given, term=bars.text[b.start():b.end()])],
                facts={"item": item, "sheet": page.sheet_number, "drawn": given})
    return _cap(DELEGATED, list(findings.values()), notes), notes


def pits_with_no_base(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    structural = "\n".join(_upper(c.text) for c in chunks
                           if (p := by_page.get(c.page_id)) and p.discipline == "structural")
    if not structural:
        return [], []
    answered = {c.page_id for c in chunks if _UNDER.search(_upper(c.text))}
    findings: dict[str, Finding] = {}
    notes: list[str] = []
    for c in chunks:
        page = by_page.get(c.page_id)
        if (page is None or c.ocr or not page.sheet_number or page.id in answered
                or page.discipline not in ("architectural", "civil", "landscape")):
            continue
        for m in _PIT.finditer(_upper(c.text)):
            name = " ".join(m[1].split())
            drawn = [] if _NOT_PIT.search(name) or name in structural else _callouts(chunks, c, _THICK, _BARS)
            key = fingerprint(BASE, page.sheet_number, name)
            if not drawn or key in findings:
                continue
            slab, t = drawn[0]
            findings[key] = Finding(
                check_type=BASE, fingerprint=key, confidence="medium",
                subject=f"Nothing shown under the slab of the {name.lower()} ({page_label(page)})"[:120],
                question=(f"{page_label(page)} details the {name.lower()} with its concrete and bars "
                          f"(\"{_quote(slab.text, t.start(), t.end())}\") but does not say what the bottom slab bears on, and no "
                          "structural sheet covers it. Please confirm whether granular fill or a base course is required "
                          "under the slab, and its thickness."),
                evidence=[_evidence(page, c, _quote(c.text, m.start(), m.end()), term=c.text[m.start(1):m.end(1)]),
                          _evidence(page, slab, _quote(slab.text, t.start(), t.end()), term=slab.text[t.start():t.end()])],
                facts={"item": name, "sheet": page.sheet_number})
    return _cap(BASE, list(findings.values()), notes), notes
