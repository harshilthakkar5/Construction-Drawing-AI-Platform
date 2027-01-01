"""Check: a tag drawn on a sheet that nothing in the set says what it is.

Warner Park (Madison 9502) bidder questions 42 and 46: A800 labels its toilet
accessories "GRAB BARS, TA-02", "TOILET TISSUE DISPENSER, TA-03" ... and also
prints TA-01 and TA-04 with no label anywhere: "What is TA-01?" A drafter who
names most of a tag family on the drawings and leaves a few bare has usually
left those few undefined.

Pure: pages and chunks in, findings out. Precision over recall, like every
check in rfi_checks:
  * a family counts only when the drawings NAME at least MIN_NAMED of its tags
    ("NAME, TA-02", "TA-02: NAME", or the tag in a legend); a family the
    drawings never name is defined somewhere else (the specs), not missing;
  * a family with more bare tags than named ones is a numbering (panel
    circuits K-47 .. K-63), not a vocabulary;
  * a family with a SCHEDULE is unscheduled_mark's, never this check's;
  * a tag that is a sheet number, or follows SEE / REFER TO, is a reference;
  * OCR text may name a tag (suppress) but never be the bare use (raise).
"""

from __future__ import annotations

import re
from collections import defaultdict

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, fingerprint, index_page_ids, normalize, page_label, referenced

CHECK = "undefined_tag"
# Named tags a family needs before a bare one means anything.
MIN_NAMED = 3

TAG = re.compile(r"(?<![\w./-])([A-Z]{1,3})-(\d{1,3}[A-Z]?)(?![\w/.-]|\.\d)")
# "GRAB BARS, TA-02": three or more letters of description, a comma, the tag.
_NAMED_BEFORE = re.compile(r"([A-Z][A-Z/&.' -]{2,}[A-Z.]),[ \t]*(?:\n[ \t]*)?([A-Z]{1,3}-\d{1,3}[A-Z]?)(?![\w/.-])")
# "TA-02: GRAB BAR", "TA-02 = GRAB BAR", "TA-02 - GRAB BAR".
_NAMED_AFTER = re.compile(r"(?<![\w./-])([A-Z]{1,3}-\d{1,3}[A-Z]?)[ \t]*(?:[:=]|\s-\s)[ \t]*[A-Z]{3,}")
# A row of its own, "DC-5 DOOR CONTACT" (9740 E502): the tag opens the line and its name, two words or more, is all that follows.
_NAMED_ROW = re.compile(r"(?m)^[ \t|]*([A-Z]{1,3}-\d{1,3}[A-Z]?)[ \t|]+(?!(?:SEE|REFER|PER|TYP|SIM|AND|AT|ON|IN|TO)\b)[A-Z]{3,}(?:[ \t]+[A-Z]{3,}){1,3}[ \t|]*$")
_LEGEND = re.compile(r"\b(LEGEND|KEY ?NOTES?|SYMBOLS?|ABBREVIATIONS?)\b")
_SCHEDULE = re.compile(r"\bSCHEDULES?\b")
# "DESTRATIFICATION FAN (DF) SCHEDULE" says what a DF is, whatever numbers it lists (7528 M-601).
_FAMILY_SCHEDULE = re.compile(r"\(([A-Z]{1,3})\)\s+SCHEDULE\b")
# "3 1/2\" RIGID INSULATION R-19 MIN", "(R-15) CLOSED CELL SPRAY FOAM": an R-value, not a tag (Denver A-622).
_INSULATION = re.compile(r"INSUL|BATT|RIGID|SPRAY FOAM|R-VALUE|\bMIN\b|\bC\.?I\.?\b")
INSULATION_WINDOW = 40


def _insulation(upper: str, start: int, end: int) -> bool:
    return bool(_INSULATION.search(upper[max(0, start - INSULATION_WINDOW):end + INSULATION_WINDOW]))


def undefined_tags(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    sheets = {normalize(p.sheet_number) for p in pages if p.sheet_number}
    named: dict[str, dict[str, tuple[Page, Chunk, int, int]]] = defaultdict(dict)
    scheduled: set[str] = set()
    in_rows: set[str] = set()
    bare: dict[tuple[str, str], list[tuple[Page, Chunk, int, int]]] = defaultdict(list)
    indexes = index_page_ids(chunks)
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None or chunk.page_id in indexes:  # a drawing list names sheets ("ES-301 SITE LIGHTING DETAILS")
            continue
        upper = chunk.text.upper()
        legend = bool(_LEGEND.search(upper))
        scheduled.update(m[1] for m in _FAMILY_SCHEDULE.finditer(upper))
        for m in TAG.finditer(upper):
            if legend:
                named[m[1]].setdefault(m[2], (page, chunk, m.start(), m.end()))
            if _SCHEDULE.search(upper):
                scheduled.add(m[1])
        for rx, group in ((_NAMED_BEFORE, 2), (_NAMED_AFTER, 1)):
            for m in rx.finditer(upper):
                family, number = m[group].split("-", 1)
                named[family].setdefault(number, (page, chunk, m.start(), m.end()))
        in_rows.update(m[1] for m in _NAMED_ROW.finditer(upper))
        if chunk.ocr:
            continue
        for m in TAG.finditer(upper):
            if not referenced(upper, m.start()) and not _insulation(upper, m.start(), m.end()):
                bare[(m[1], m[2])].append((page, chunk, m.start(), m.end()))

    # A row settles its own tag and never makes the family count: 7952's curtain wall list would raise CCW-550.
    bare = {key: v for key, v in bare.items() if "-".join(key) not in in_rows}
    findings: list[Finding] = []
    for family, members in sorted(named.items()):
        if len(members) < MIN_NAMED or family in scheduled:
            continue
        tags = {n for f, n in bare if f == family}
        # "DUCTS … INSTALLED LEVEL OF R-8" beside "R-13 BATT INSULATION": the family is R-values.
        if family == "R" and any(_insulation(c.text.upper(), a, b) for _, c, a, b in members.values()):
            continue
        if any(normalize(f"{family}{n}") in sheets for n in tags | set(members)):
            continue  # the family is sheet numbers
        missing = sorted(tags - set(members))
        if not missing or len(missing) > len(members):
            continue
        example_n = sorted(members)[0]
        ex_page, ex_chunk, ex_start, ex_end = members[example_n]
        example = _quote(ex_chunk.text, ex_start, ex_end)
        if len(example) <= ex_end - ex_start + 2:  # a legend line read as the tag alone: take its words too
            example = " ".join(ex_chunk.text[ex_start:ex_end + 50].split())[:60]
        named_list = ", ".join(f"{family}-{n}" for n in sorted(members)[:6])
        for number in missing:
            tag = f"{family}-{number}"
            places = bare[(family, number)]
            evidence, on = [], []
            for page, chunk, start, end in places:
                if page_label(page) in on:
                    continue
                on.append(page_label(page))
                if len(evidence) < 4:
                    evidence.append(_evidence(page, chunk, _quote(chunk.text, start, end), term=chunk.text[start:end]))
            evidence.append(_evidence(ex_page, ex_chunk, example, role="context",
                                      term=ex_chunk.text[ex_start:ex_end].split(",")[-1].strip() or None))
            where = ", ".join(on[:4])
            findings.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, normalize(tag)),
                confidence="medium",
                subject=f"{tag} on {where} is not identified on the drawings",
                question=(
                    f"{tag} is shown on {where}, but no label, legend or schedule in the drawings says what it is, "
                    f"while {named_list} are named (e.g. \"{example}\"). Please identify {tag} or correct the tag."
                ),
                evidence=evidence,
                facts={"tag": tag, "family": family, "named": [f"{family}-{n}" for n in sorted(members)],
                       "sheets": on},
            ))
    notes: list[str] = []
    return _cap(CHECK, findings, notes), notes
