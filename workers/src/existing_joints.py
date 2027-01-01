"""Check: new footings drawn against an existing foundation with nothing tying them together — no model.

Rockford Conklin school: S101 and S102 say "BOTTOM OF NEW FOOTING TO MATCH BOTTOM OF EXIST.
FOOTING" where the addition meets the old building, and no sheet says whether the two are
dowelled, bonded or kept apart. S401 only dowels the new SLAB to the old one. Addendum 3 added
"DRILLED AND EPOXY REBAR FROM FOOTING AND FOUNDATION WALL INTO THE EXISTING".

They meet when a note matches the new footing's bottom, top or step to the existing one, or
abuts them; an EXISTING FOOTING label alone may be the neighbour's. "WHERE NEW FOOTINGS ABUT
EXISTING …" is a general note, for a case that may not occur. Any structural text (OCR too)
that dowels, drills, embeds, isolates or details new foundation to existing answers it, unless
a slab is named beside it. Silent when a structural sheet was not uploaded or not read.
Pure: pages and chunks in, findings out.
"""

from __future__ import annotations

import re
from collections import defaultdict

from missing_schedules import MIN_CHARS
from rfi_checks import (Chunk, Finding, Page, _evidence, _one_per_page_first, _upper, _where,
                        fingerprint, set_incomplete)

CHECK = "existing_foundation_joint"
_OLD = r"(?:\bEXIST(?:ING|\.)?|\bEX\.|\(E\))\s+(?:(?:ADJACENT|ADJ\.?|BUILDING|BLDG\.?|CONC(?:RETE|\.)?|WALL|SPREAD|STRIP|BOT(?:TOM|\.)?|PERIMETER)\s+){0,3}"
_FOUNDATION = r"(?:FOOTINGS?|FTGS?|FOUNDATIONS?|FDNS?|FNDS?|GRADE\s+BEAMS?|(?:STEM|FROST)\s+WALLS?)\b"
# "EXISTING / FOUNDATION AND / FRAMING PLANS" is a sheet title run into a note (Madison 9086 S100).
_EXISTING = re.compile(_OLD + _FOUNDATION + r"(?!\.?\s+(?:AND\s+\w+\s+)?(?:PLANS?|DETAILS?|DRAWINGS?)\b)")
_LEVEL = re.compile(r"\b(?:BOT(?:TOM)?|TOP|ELEV(?:ATIONS?)?|STEP(?:PED)?|[BT]\s*[./]\s*O?)\b|\b[BT]/")
_MATCH = re.compile(r"\bMATCH(?:ES|ING)?\b")
_ABUT = re.compile(r"\bNEW\b[^.]{0,40}\bABUT|\bABUT[^.]{0,40}\bNEW\b")
_GENERAL = re.compile(r"\b(?:WHERE|IF|WHEN)\b")
_NEAR = 70
_OLD_WORD = re.compile(r"\bEXIST(?:ING|\.)?|\bEX\.|\(E\)")
_FOUNDATION_WORD = re.compile(r"\b" + _FOUNDATION)
_OLD_CONCRETE = re.compile(_OLD + r"(?:CONC(?:RETE)?|WALLS?)\b")
_JOIN = re.compile(r"\b(?:DOWEL\w*|DWLS?|DRILL\w*|EPOX\w*|ADHESIVE|HILTI|EMBED\w*|GROUT\s+INTO|KEYWAY|CONNECTION|"
                   r"(?:ISOLATION|EXPANSION|COLD)\s+JOINT|JOINT\s+FILLER|BOND\s?BREAK\w*)\b")
# '4" SEPERATION JOINT' all round an addition (Meridian Middle School S1.01) keeps two buildings apart wherever it is
# printed, in either order of its two lines.
_APART = re.compile(r"\bSEP[AE]RATION\s+JOINT|\bJOINT\s+(?:[\d /]+\"\s*)?SEP[AE]RATION\b")
_SLAB = re.compile(r"\bSLABS?\b|\bS\.?O\.?G\b")
_INTO = re.compile(r"\b(?:DOWEL|DWL|DRILL|EPOX|EMBED|GROUT)[^.]{0,60}\bINTO\s+(?:\w+\s+){0,3}" + _OLD + _FOUNDATION)
_DETAILED = re.compile(r"\bNEW\s+(?:[A-Z.]+\s+){0,3}(?:TO|AT)\s+" + _OLD + _FOUNDATION)
_JOIN_NEAR = 120


def meetings(text: str) -> list[tuple[int, int]]:
    """Where a note sets a new footing against the existing one. Pure."""
    upper, out = _upper(text), []
    for m in _EXISTING.finditer(upper):
        a = max(0, m.start() - _NEAR)
        near = upper[a : m.start()] + " | " + upper[m.end() : m.end() + _NEAR]
        if ((_MATCH.search(near) and _LEVEL.search(near)) or _ABUT.search(near)) and not _GENERAL.search(upper[a : m.start()]) \
                and not (out and m.start() - out[-1][1] < _NEAR):  # one note naming it twice
            out.append((m.start(), m.end()))
    return out


def answered(text: str) -> bool:
    """Whether this text says how new foundation and existing are joined or kept apart. Pure."""
    upper = _upper(text)
    if _INTO.search(upper) or _DETAILED.search(upper) or _APART.search(upper):
        return True
    # In any order: a turned sheet's OCR lines come last line first ("EXISTING. / FOUNDATION WALL INTO THE /
    # FROM FOOTING AND / DRILLED AND EPOXY REBAR", Rockford's S101 once Addendum 3 had answered this).
    for m in _OLD_WORD.finditer(upper):
        near = upper[max(0, m.start() - _JOIN_NEAR) : m.end() + _JOIN_NEAR]
        if _JOIN.search(near) and (_FOUNDATION_WORD.search(near) or _OLD_CONCRETE.match(upper, m.start())) and not _SLAB.search(near):
            return True
    return False


def existing_foundation_joints(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    structural = {p.id: p for p in pages if p.discipline == "structural"}
    read: dict[str, int] = defaultdict(int)
    hits = []
    for c in chunks:
        if c.page_id not in structural:
            continue
        if answered(c.text):
            return [], []
        read[c.page_id] += len(c.text)
        hits += [(structural[c.page_id], c, a, b) for a, b in meetings(c.text)]
    if not hits or any(read[i] < MIN_CHARS for i in structural) or set_incomplete(pages, chunks, "structural"):
        return [], []
    evidence = _one_per_page_first([
        _evidence(p, c, " ".join(c.text[max(0, a - _NEAR) : b + _NEAR].split()), term=c.text[a:b])
        for p, c, a, b in sorted(hits, key=lambda h: h[0].combined_page_number or 0)])
    where = _where(evidence)
    return [Finding(
        check_type=CHECK,
        fingerprint=fingerprint(CHECK),
        confidence="medium",
        subject=f"New footing meets the existing footing with no connection shown ({where})"[:120],
        question=(f"The new footing meets the existing footing on {where}, but no structural sheet in the set shows how the new "
                  "footing and foundation wall join the existing ones. Please provide the joint: drilled dowels "
                  "into the existing concrete (size, spacing and embedment), or an isolation joint."),
        evidence=evidence,
        facts={"shownOn": where},
    )], []
