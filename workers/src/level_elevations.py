"""Check: one named floor level marked at two different elevations — no model.

A level head ("SECOND FLOOR" over "114'-0\"") is drawn on every building section,
wall section and elevation, by the architect and often by the engineer. When the
height of a floor changes late, some sheets keep the old number, and the top of an
elevated slab is then given two ways — library CE-08-01-Q03 (top-of-slab elevation
per area) and CE-08-13-Q02 (ramp ends against the level elevations).

Pure: pages and chunks in, findings out. Precision over recall:
  * a reading is a line holding ONLY a level's name (FIRST/2ND FLOOR, LEVEL 3,
    MEZZANINE, BASEMENT) with its elevation alone on the next line, or after
    EL. / = on the same line — "SECOND FLOOR PLAN" over "12'-0\"" is a view title
    and its ceiling height, "LEVEL 1" over "24'-7 3/4\" R.O." a rough opening;
  * some exports store the height BEFORE the name ("16' - 0\"" then "LEVEL 2", Madison 7662),
    so the line after the name is whatever comes next: a height above the name that is not
    itself under another level's name leaves that head unread;
  * ROOF is never read: a sloped roof has a different height at every section;
  * a sheet printing two heights for one level (a split level) leaves that level alone,
    as do three or more heights in all;
  * two heights 10 ft or more apart are two DATUMS (0'-0" against 100'-0"), not a
    conflict; under an inch apart they are one height rounded two ways;
  * OCR text never counts.
Blind spot: a project of two buildings whose floors share names but not heights
would read as a conflict; the finding names both sheets so a person sees it at once.
Measured over five bid sets (~640 sheets): every level printed twice agrees, so it
fires nowhere; its positive case is a test.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint

CHECK = "level_elevation_conflict"

_ORDINALS = {
    "1ST": "FIRST", "2ND": "SECOND", "3RD": "THIRD", "4TH": "FOURTH", "5TH": "FIFTH",
    "6TH": "SIXTH", "7TH": "SEVENTH", "8TH": "EIGHTH", "9TH": "NINTH",
}
_ORD = r"(?:FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|[1-9](?:ST|ND|RD|TH)|GROUND|BASEMENT|LOWER|UPPER|MAIN)"
_NAME = rf"(?:{_ORD}\s+(?:FLOOR|LEVEL)|LEVEL\s+[0-9]{{1,2}}[A-Z]?|LEVEL\s+[A-Z][0-9]?|MEZZANINE|MEZZ\.?|BASEMENT)"
_VALUE = r"""(\d{1,3})\s*'\s*-?\s*(\d{1,2})(?:\s+(\d{1,2})/(\d{1,2}))?\s*\""""
_LABEL_LINE = re.compile(rf"^[ \t]*({_NAME})[ \t]*$", re.M)
_VALUE_LINE = re.compile(rf"""[ \t]*(?:(?:EL\.?|ELEV\.?|ELEVATION)[ \t]*)?[=:]?[ \t]*{_VALUE}[ \t]*$""", re.M)
_SAME_LINE = re.compile(rf"""^[ \t]*({_NAME})[ \t]*(?:EL\.?|ELEV\.?|ELEVATION|=|:)[ \t]*[=:]?[ \t]*{_VALUE}[ \t]*$""", re.M)
# A height alone on its line, "0\"" and "-1' - 6\"" included.
_HEIGHT = re.compile(r"""[ \t]*[-+]?[ \t]*(?:\d{1,3}[ \t]*'[ \t]*-?[ \t]*)?\d{1,2}(?:[ \t]+\d{1,2}/\d{1,2})?[ \t]*\"[ \t]*""")

MIN_DIFF = 1.0          # inches
MAX_DIFF = 10 * 12.0    # inches: further apart is another datum


def _name(raw: str) -> str:
    words = raw.replace(".", "").split()
    words = [_ORDINALS.get(w, w) for w in words]
    return "MEZZANINE" if words == ["MEZZ"] else " ".join(words)


def _inches(m: re.Match, first: int) -> float:
    feet, inch, num, den = (m[first + i] for i in range(4))
    return int(feet) * 12 + int(inch) + (int(num) / int(den) if num and int(den) else 0)


def _height_first(upper: str, start: int) -> bool:
    """Whether the level name at `start` has its height on the line above it. Pure."""
    above = upper[:start].split("\n")[-3:-1]
    return bool(above) and bool(_HEIGHT.fullmatch(above[-1])) and not (
        len(above) == 2 and _LABEL_LINE.fullmatch(above[0])
    )


def readings(text: str) -> list[tuple[str, float, str, int, int]]:
    """(level name, elevation in inches, the elevation as printed, start, end) for
    every level head in this text. Pure."""
    upper = _upper(text)
    out = []
    for m in _SAME_LINE.finditer(upper):
        out.append((_name(m[1]), _inches(m, 2), " ".join(text[m.start(2):m.end()].split()), m.start(1), m.end()))
    for m in _LABEL_LINE.finditer(upper):
        nl = upper.find("\n", m.end())
        if nl == -1:
            continue
        v = _VALUE_LINE.match(upper, nl + 1)
        if v and not _height_first(upper, m.start()):
            out.append((_name(m[1]), _inches(v, 1), " ".join(text[v.start(1):v.end()].split()), m.start(1), v.end()))
    return out


def level_elevation_conflicts(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    seen: dict[str, list] = {}
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None or not page.sheet_number or chunk.ocr:
            continue
        for name, value, printed, start, end in readings(chunk.text):
            seen.setdefault(name, []).append((page, chunk, value, printed, _quote(chunk.text, start, end)))

    findings: list[Finding] = []
    notes: list[str] = []
    for name, rows in sorted(seen.items()):
        per_sheet: dict[str, list[float]] = {}
        for page, _, value, *_ in rows:
            per_sheet.setdefault(page.id, []).append(value)
        if any(max(v) - min(v) >= MIN_DIFF for v in per_sheet.values()):
            continue  # a sheet with two heights for one level: a split level
        groups: list[list] = []
        for row in sorted(rows, key=lambda r: r[2]):
            if groups and row[2] - groups[-1][0][2] < MIN_DIFF:
                groups[-1].append(row)
            else:
                groups.append([row])
        if len(groups) != 2 or groups[1][0][2] - groups[0][0][2] >= MAX_DIFF:
            continue
        # The height most sheets give first: the odd one out is the likelier slip.
        groups.sort(key=lambda g: -len({r[0].id for r in g}))
        (p1, c1, _, e1, q1), (p2, c2, _, e2, q2) = groups[0][0], groups[1][0]
        level = name.title()
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, name),
            confidence="medium",
            subject=f"{level} elevation: {e1} on {p1.sheet_number}, {e2} on {p2.sheet_number}",
            question=(
                f"{p1.sheet_number} marks the {level} at {e1} (\"{q1}\") and {p2.sheet_number} at {e2} "
                f"(\"{q2}\"). Please confirm the elevation of the {level}."
            ),
            evidence=[_evidence(p1, c1, q1, term=e1), _evidence(p2, c2, q2, term=e2)],
            facts={"level": level, "values": [e1, e2], "sheets": [p1.sheet_number, p2.sheet_number],
                   "sheetsPerValue": [len({r[0].id for r in groups[0]}), len({r[0].id for r in groups[1]})]},
        ))
    return _cap(CHECK, findings, notes), notes
