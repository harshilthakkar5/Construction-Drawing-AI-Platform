"""Check: roof deck the structural drawings call out, in a set with no roof plan — no model.

Madison 9361 bidder Q8: the metal deck schedule lists RD-1 for the elevator roofs and
S1007-1, the 7th floor plan, marks RD-1 at Elevators 01 and 03, but neither the
architect nor structure draws a roof plan for them (the architect's was added by
addendum). Slopes, edges, drains and the roofing itself are then nowhere.

Only when the sheet index is in the set and lists no roof plan either: without it a roof
plan may simply not have been uploaded. Any line saying ROOF PLAN answers it. OCR text
may show one, never raise it. Pure: pages and chunks in, findings out.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint, page_label, sheet_index

CHECK = "roof_plan_missing"

_SCHEDULE = re.compile(r"\bDECK\s+SCHEDULE\b")
# "RD-1", with the place the schedule gives it: "RD-1/ELEVATOR" over "ROOF".
_MARK = re.compile(r"(?m)^[ \t]*(RD-?\d{1,2})\b(?:[ \t]*/[ \t]*([A-Z][A-Z ]*(?:\n[ \t]*ROOF\b)?))?")
_ROOF_PLAN = re.compile(r"\bROOF\s+(?:LEVEL\s+)?(?:FLOOR\s+|FRAMING\s+|DECK\s+)?PLANS?\b|\bPLANS?\s*[-–]\s*(?:[A-Z]+\s+)?ROOF\b")


def missing_roof_plans(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    if not sheet_index(pages, chunks) or any(_ROOF_PLAN.search(_upper(c.text)) for c in chunks):
        return [], []
    by_page = {p.id: p for p in pages}
    structural = [c for c in chunks if not c.ocr and (p := by_page.get(c.page_id)) and p.discipline == "structural" and p.sheet_number]
    scheduled = {}
    for c in structural:
        upper = _upper(c.text)
        if _SCHEDULE.search(upper):
            for m in _MARK.finditer(upper):
                scheduled.setdefault(m[1], (c, m))
    findings: list[Finding] = []
    for mark, (table, m) in sorted(scheduled.items()):
        placed: dict[str, tuple] = {}
        for c in structural:
            hit = None if c.page_id == table.page_id else re.search(rf"(?<![\w-]){re.escape(mark)}(?![\w-])", _upper(c.text))
            if hit:
                placed.setdefault(c.page_id, (c, hit))
        if not placed:
            continue
        where = " ".join((m[2] or "").split())
        name = f"{mark} ({where.lower()})" if where else mark
        plans = [by_page[i] for i in placed]
        sheets = ", ".join(page_label(p) for p in plans[:3])
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, mark),
            confidence="medium",
            subject=f"No roof plan for the roof deck {name} on {sheets}"[:120],
            question=(f"{page_label(by_page[table.page_id])} schedules roof deck {name} and {sheets} {'marks' if len(plans) == 1 else 'mark'} it, "
                      "but the set and its sheet index have no architectural or structural roof plan. Please provide the roof plan for this "
                      "roof, with its extent, slope, edges and drainage."),
            evidence=[*(_evidence(by_page[i], c, _quote(c.text, h.start(), h.end()), term=c.text[h.start():h.end()])
                        for i, (c, h) in list(placed.items())[:3]),
                      _evidence(by_page[table.page_id], table, _quote(table.text, m.start(1), m.end()), role="context",
                                term=table.text[m.start(1):m.end(1)])],
            facts={"mark": mark, "location": where, "sheets": [p.sheet_number for p in plans]},
        ))
    notes: list[str] = []
    return _cap(CHECK, findings, notes), notes
