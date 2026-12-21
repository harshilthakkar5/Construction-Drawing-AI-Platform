"""Check: one pit given two different depths by two disciplines — no model.

A sump, elevator pit or dock leveler pit is drawn by the structural engineer and
sized by someone else (the plumber's basin, the elevator or leveler supplier),
so its depth is often printed twice. 9358 (Bartillon) is the shape: P600 asks
for a "36\" DEEP, 24\" DIAMETER SUMP BASIN" and S8.00 details a "24\"x24\"x3'-0\"
DEEP SUMP PIT" — the two agree, and the check says nothing. Library questions
CE-05-01 Q01/Q03, CE-05-02 Q02, CE-05-04 Q01.

Pure: pages and chunks in, findings out. Precision over recall:
  * a depth counts only when printed beside the pit's own name ("36\" DEEP",
    "DEPTH = 5'-0\""), in the same sentence, and the only depth there;
    a MIN or MAX is a limit, never compared;
  * a sheet printing two depths for one kind of pit means the project has
    several, and that kind is left alone — so are three or more depths;
  * the two depths come from sheets of DIFFERENT disciplines and differ by at
    least MIN_DIFF_IN; pits named for different uses (ELEVATOR vs SEWAGE) are two pits.
Measured over five bid sets (~640 sheets): one pit has two depths (9358), they agree.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint

CHECK = "pit_depth_conflict"
MIN_DIFF_IN = 2.0
WINDOW = 60

KINDS = {
    "sump pit": re.compile(r"\bSUMP\s+(?:PIT|BASIN)S?\b"),
    "elevator pit": re.compile(r"\bELEV(?:ATOR|\.)?\s+PITS?\b"),
    "dock leveler pit": re.compile(r"\b(?:DOCK\s+)?LEVELL?ER\s+PITS?\b"),
}
_LEN = r"""(\d{1,2}'\s*-\s*\d{1,2}(?:\s+\d/\d)?"|\d{1,3}(?:\s+\d/\d)?")"""
_DEPTH = re.compile(_LEN + r"""\s*(MIN|MAX)?\w*\.?\s*DEEP\b|\bDEPTH\s*[=:]?\s*""" + _LEN + r"""(?:\s*(MIN|MAX))?""")
_CUT = re.compile(r"\.\s|;|\bNOTES?:")
_USES = ("ELEVATOR", "SEWAGE", "EJECTOR", "STORM", "GREASE", "FLOOR", "OIL")


def inches(text: str) -> float:
    """3'-0" → 36, 24" → 24, 10 1/2" → 10.5. Pure; `text` is a _LEN match."""
    m = re.match(r"""(?:(\d+)'\s*-\s*)?(\d+)(?:\s+(\d)/(\d))?\"""", text)
    whole = int(m[1] or 0) * 12 + int(m[2])
    return whole + (int(m[3]) / int(m[4]) if m[3] else 0)


def depth_readings(text: str) -> list[tuple[str, float, str, str, int, int]]:
    """(kind, inches, printed depth, use word, start, end) for every pit name
    with exactly one depth beside it in its own sentence. Pure."""
    upper = _upper(text)
    out = []
    for kind, rx in KINDS.items():
        for m in rx.finditer(upper):
            lo = max(0, m.start() - WINDOW)
            before = _CUT.split(upper[lo:m.start()])[-1]
            after = _CUT.split(upper[m.end():m.end() + WINDOW])[0]
            start, end = m.start() - len(before), m.end() + len(after)
            depths = [d for d in _DEPTH.finditer(upper, start, end) if not (d[2] or d[4])]
            limits = [d for d in _DEPTH.finditer(upper, start, end) if d[2] or d[4]]
            if len(depths) != 1 or limits:
                continue
            d = depths[0]
            printed = d[1] or d[3]
            near = upper[start:end]
            use = next((u for u in _USES if re.search(rf"\b{u}\b", near)), "")
            out.append((kind, inches(printed), " ".join(printed.split()), use,
                        min(m.start(), d.start()), max(m.end(), d.end())))
    return out


def pit_depth_conflicts(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    readings: dict[str, list] = {}
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None or not page.discipline or chunk.ocr:
            continue
        for kind, depth, printed, use, start, end in depth_readings(chunk.text):
            quote = _quote(chunk.text, start, end)
            readings.setdefault(kind, []).append((page, chunk, depth, printed, use, quote))

    findings: list[Finding] = []
    notes: list[str] = []
    for kind, rows in sorted(readings.items()):
        per_sheet: dict[str, set[float]] = {}
        for page, _, depth, *_ in rows:
            per_sheet.setdefault(page.id, set()).add(depth)
        if any(max(d) - min(d) >= MIN_DIFF_IN for d in per_sheet.values()):
            continue  # one sheet with two depths: the project has several of these pits
        groups: list[list] = []
        for row in sorted(rows, key=lambda r: r[2]):
            if groups and row[2] - groups[-1][0][2] < MIN_DIFF_IN:
                groups[-1].append(row)
            else:
                groups.append([row])
        if len(groups) != 2:
            continue
        a, b = groups
        pair = next(((x, y) for x in a for y in b if x[0].discipline != y[0].discipline), None)
        if pair is None:
            continue
        (p1, c1, _, d1, u1, q1), (p2, c2, _, d2, u2, q2) = pair
        if u1 and u2 and u1 != u2:
            continue
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, kind),
            confidence="medium",
            subject=f"{kind.capitalize()} depth: {d1} on {p1.sheet_number}, {d2} on {p2.sheet_number}",
            question=(
                f"{p1.sheet_number} gives the {kind} as {d1} deep (\"{q1}\") and {p2.sheet_number} as {d2} deep "
                f"(\"{q2}\"). Please confirm the {kind} depth."
            ),
            evidence=[_evidence(p1, c1, q1, term=d1), _evidence(p2, c2, q2, term=d2)],
            facts={"kind": kind, "depths": [d1, d2], "sheets": [p1.sheet_number, p2.sheet_number]},
        ))
    return _cap(CHECK, findings, notes), notes
