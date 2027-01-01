"""Check: a steel column on a foundation plan whose size the base plate schedule does not list — no model.

Durham Elementary School C: S1.2 stands an HSS8x8x1/2 column on footing CF9, and S5.1's
COLUMN BASE PLATE SCHEDULE gives a plate and anchor rods for HSS4x4, HSS5x5, HSS7x7 and W8.

Precision over recall:
  * only a schedule whose heading names no one use ("TYPICAL BRBF COLUMN BASE PLATE SCHEDULE"
    speaks for braced frames) and that lists two sizes or more; every size printed anywhere
    on its sheet counts as listed, by outside size or nominal depth, whatever the wall or weight;
  * only a kind of section (HSS or W) the schedule lists;
  * only sizes on a FOUNDATION PLAN that is no framing plan: a column schedule also lists posts
    that start on a beam (VA Gainesville SJ-601's HSS4X4);
  * a size tagged anywhere with a plate mark (8027's HSS14x6 over BP3) or printed beside BASE
    PLATE is answered; an existing column, a lintel or a brace says nothing;
  * text read by OCR never raises one. Pure: pages and chunks in, findings out.
"""

from __future__ import annotations

import re
from collections import defaultdict

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _one_per_page_first, _quote, _upper, _where, fingerprint, page_label

CHECK = "base_plate_missing"
_HEADING = re.compile(r"(?m)^([^\n]*?)\bBASE\s?PL(?:ATE)?S?\b\.?[^\n]{0,30}?\bSCHED(?:ULE)?\b")
_PLAIN = {"TYPICAL", "TYP", "STEEL", "COLUMN", "COLUMNS", "COL", "HSS", "AND"}
_POINTER = {"SEE", "REFER", "REF", "PER", "FOR", "TO", "IN", "FROM"}
_ALL_OTHERS = re.compile(r"\bALL\s+OTHERS?\b|\bOTHER\s+(?:COLUMNS?|SIZES?)\b")
# "HSS8X8X1/2", "HSS 6X6"; never a round or a decimal size, nor an angle's "X1/4".
_HSS = re.compile(r"(?<![A-Z0-9])HSS\s?(\d{1,2})\s?X\s?(\d{1,2})(?![\d./\"']|\s\d+/)(?:\s?X\s?\d+(?:/\d+)?)?")
_W = re.compile(r"(?<![A-Z0-9])W(\d{1,2})\s?X\s?\d{2,3}(?![\d.'\"/])")
_W_LISTED = re.compile(r"(?<![A-Z0-9])W(\d{1,2})(?!\d)")
_PLAN = re.compile(r"(?m)^[ \t]*(?:[A-Z0-9 /&-]{0,40}\b)?(FOUNDATION|FOOTING|FRAMING)S?\b(?:\s*(?:&|AND|/)\s*[A-Z ]{1,20})?\s+PLANS?[ \t]*(?:[-–][^\n]{0,30})?$")
_POINTS_AT = re.compile(r"\b(?:SEE|REFER|REF|PER|FOR|ON|TO|FROM|SHOWN)\b")
_OWN_PLATE = re.compile(r"\bBP-?\s?\d")
_NOT_A_COLUMN = re.compile(r"\b(?:EXIST(?:ING)?|EX|LINTEL|BRACE|BRACING|BEAM|JAMB|HEADER|GIRT|RAIL|GUARD\w*|BOLLARD|GATE|FENCE)\b|\(E\)"
                           r"|\(\d+\s?K\)")  # a brace with its force, nav tower S-201: "(35K) HSS5X5X3/8"
_BASE = re.compile(r"\bBASE\s?PL(?:ATE)?S?\b")
TAG_NEAR = 30                   # the plate mark is printed right under the size
BASE_NEAR = 300


def _plans(text: str) -> set[str]:
    """The kinds of plan a sheet titles itself: {"FOUNDATION", "FRAMING"}. Pure."""
    kinds = set()
    for m in _PLAN.finditer(text):
        before = text[: m.start()].rstrip().rsplit("\n", 1)[-1]
        if not _POINTS_AT.search(m[0]) and not re.search(r"\b(?:SEE|REFER|PER|FOR|ON|TO|THE)$", before.strip()):
            kinds.add("FRAMING" if m[1] == "FRAMING" else "FOUNDATION")
    return kinds


def _sizes(text: str, listed: bool = False) -> list[tuple[str, int, int]]:
    """(size, start, end) of every section printed: "HSS8x8", "W12". Pure."""
    found = [(f"HSS{max(int(m[1]), int(m[2]))}x{min(int(m[1]), int(m[2]))}", m.start(), m.end())
             for m in _HSS.finditer(text) if min(int(m[1]), int(m[2])) >= 2]
    return found + [(f"W{m[1]}", m.start(), m.end()) for m in (_W_LISTED if listed else _W).finditer(text)
                    if 4 <= int(m[1]) <= 44]


def missing_base_plates(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    structural = {p.id: p for p in pages if p.discipline == "structural"}
    texts = [(structural[c.page_id], c, _upper(c.text)) for c in chunks if c.page_id in structural]
    said: dict[str, str] = defaultdict(str)
    for page, _, upper in texts:
        said[page.id] += "\n" + upper

    schedules: dict[str, tuple] = {}
    one_use: set[str] = set()
    for page, chunk, upper in texts:
        for m in _HEADING.finditer(upper):
            words = set(re.findall(r"[A-Z]+", m[1]))
            if words & _POINTER:
                continue
            if words - _PLAIN:
                one_use.add(page.id)
            elif _ALL_OTHERS.search(upper):
                return [], []
            elif not chunk.ocr and len({s for s, _, _ in _sizes(upper, listed=True)}) >= 2:
                schedules.setdefault(page.id, (page, chunk, m))
    schedules = {i: s for i, s in schedules.items() if i not in one_use}
    if not schedules:
        return [], []
    listed = {s for i in {*schedules, *one_use} for s, _, _ in _sizes(said[i], listed=True)}
    kinds = {s[0] for s in listed}

    plans = {i for i in structural if _plans(said[i]) == {"FOUNDATION"}}
    columns: dict[str, list] = defaultdict(list)
    answered: set[str] = set()
    for page, chunk, upper in texts:
        for size, a, b in _sizes(upper):
            near = upper[max(0, a - TAG_NEAR) : b + TAG_NEAR]
            if _BASE.search(upper[max(0, a - BASE_NEAR) : b + BASE_NEAR]) or _OWN_PLATE.search(near):
                answered.add(size)
            if (page.id in plans and page.id not in schedules and not chunk.ocr and size not in listed and size[0] in kinds
                    and not _NOT_A_COLUMN.search(near)):
                columns[size].append((page, chunk, a, b))

    page, chunk, m = next(iter(schedules.values()))
    where = page_label(page)
    heading = _evidence(page, chunk, _quote(chunk.text, m.start(), m.end()), role="context", term=chunk.text[m.start() : m.end()].strip("| \t"))
    findings: list[Finding] = []
    for size, found in sorted(columns.items()):
        if size in answered:
            continue
        evidence = _one_per_page_first([_evidence(p, c, _quote(c.text, a, b), term=c.text[a:b]) for p, c, a, b in found])
        printed = " ".join(evidence[0]["_term"].split())
        seen = _where(evidence)
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, size),
            confidence="medium",
            subject=f"{size} column on {seen} is not in the base plate schedule"[:120],
            question=(f"{seen} shows a steel column {printed} on the foundation plan. The base plate schedule on {where} lists "
                      f"no {size} column, so its base plate, anchor rods and embedment are not given. Please provide them, or "
                      "confirm the column size."),
            evidence=[*evidence[:4], heading],
            facts={"size": size, "shownOn": seen, "scheduleOn": where},
        ))
    notes: list[str] = []
    return _cap(CHECK, findings, notes), notes
