"""Check: one concrete element given two different values on two sheets — no model.

The commonest real concrete RFI is the same element printed twice and disagreeing.
Port Authority PAT-784.219's bidders asked: trench drain concrete 4000 psi on S100
and 5000 psi on C706; housekeeping pads 6" on the architectural sections and 4" on
the structural detail; slab insulation 2" on S403 and 4" elsewhere. This reads three
such values — concrete strength, housekeeping/equipment pad thickness, insulation
under or at the edge of a slab — and asks when one element gets two.

Pure: pages and chunks in, findings out. Precision over recall:
  * a value counts only printed right beside the element's own name
    ("FOOTINGS 3000 PSI", "SLAB-ON-GROUND (F'C=4,000 PSI)", "6\" HOUSEKEEPING PAD");
    a table whose columns read out of order gives no reading, never a wrong one;
  * INTERIOR / EXTERIOR beside the element makes it another element;
  * a MIN or MAX is a limit, masonry and grout strengths are not concrete, OCR
    text never counts;
  * a sheet printing two values for one element means the project has several,
    and that element is left alone — so are three or more values;
  * the two values come from two different sheets, and for a pad or insulation
    from two DISCIPLINES: one engineer printing 4" at a vault pad on the foundation
    plan and 6" under the mezzanine units (9782 Ops S101A, S201) is drawing two pads.
Measured over five bid sets (~640 sheets): every element printed twice agrees,
so it fires nowhere; its positive cases are tests.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _upper, fingerprint

CHECK = "element_value_conflict"

# Not after a feet mark or a digit: 3'-6" is a length, never a thickness.
_NOT_FEET = r"""(?<!['\d])(?<!'\s)(?<!'-)(?<!'\s-\s)"""
_INCHES = r"""(\d{1,2}(?:\s+\d/\d)?)\s*\""""
_UNIT = r"""(?:THICK|THK\.?|HIGH|HT\.?|TALL)"""

_STRENGTH_ELEMENTS = {
    "footings": r"FOOTINGS?|FTGS?\.?",
    "foundation walls": r"(?:FOUNDATION\s+)?WALLS?",
    "piers": r"PIERS?",
    "grade beams": r"GRADE\s+BEAMS?",
    "pile caps": r"PILE\s+CAPS?",
    "slab on grade": r"SLABS?[\s-]+ON[\s-]+(?:GRADE|GROUND)",
    "elevated slabs": r"ELEVATED\s+SLABS?",
    "columns": r"COLUMNS?",
    "curbs": r"CURBS?(?:\s+(?:AND|&)\s+GUTTERS?)?",
    "sidewalks": r"SIDEWALKS?",
    "pavement": r"PAVEMENT|PAVING",
    "trench drains": r"TRENCH\s+DRAINS?",
    "housekeeping pads": r"(?:HOUSEKEEPING|EQUIPMENT|EQUIP\.)\s+PADS?",
}
_QUAL = r"""(?:\s*\(?\s*(INTERIOR|EXTERIOR)\s*\)?)?"""
_STRENGTH = {
    key: re.compile(
        rf"""\b(?:{words}){_QUAL}\s*[:,=-]?\s*\(?\s*(?:CONC(?:RETE|\.)?\s*)?(?:F[’']?C\s*=?\s*)?"""
        rf"""(\d{{1,2}},?\d00)\s*PSI\b(\s*(?:MIN|MAX))?"""
    )
    for key, words in _STRENGTH_ELEMENTS.items()
}
_MASONRY = re.compile(r"\b(?:MASONRY|CMU|BLOCK|GROUT|MORTAR)\b")

_PAD = r"(?:HOUSEKEEPING|EQUIPMENT|EQUIP\.)\s+PADS?"
_PAD_BEFORE = re.compile(rf"""{_NOT_FEET}\b{_INCHES}\s*{_UNIT}?\s*(?:CONC(?:RETE|\.)?\s+)?{_PAD}\b""")
_PAD_AFTER = re.compile(rf"""\b{_PAD}\s*[:,-]?\s*{_NOT_FEET}\b{_INCHES}\s*{_UNIT}\b""")

_INSUL = r"""(?:THICK\s+|THK\.?\s+)?(?:(?:RIGID|XPS|EPS|EXTRUDED\s+POLYSTYRENE|FOAM)\s+)*INSULATION\s+"""
_UNDER_SLAB = re.compile(rf"""{_NOT_FEET}\b{_INCHES}\s*{_INSUL}(?:UNDER|BELOW|BENEATH)\s+(?:THE\s+|ENTIRE\s+|ALL\s+)?SLABS?\b""")
_SLAB_EDGE = re.compile(rf"""{_NOT_FEET}\b{_INCHES}\s*{_INSUL}(?:AT\s+|ALL\s+AROUND\s+|AROUND\s+)?(?:THE\s+)?SLAB\s+(?:PERIMETER|EDGES?)\b""")
_LIMIT_AFTER = re.compile(r"\s*(?:MIN(?:IMUM|\.)?|MAX(?:IMUM|\.)?|BEYOND|LARGER|WIDER)\b")

# Values closer than this are one value printed two ways.
MIN_DIFF = {"strength": 250.0, "pad": 1.0, "insulation": 0.5}
CROSS_DISCIPLINE = {"pad", "insulation"}
WHAT = {"strength": "concrete strength", "pad": "thickness", "insulation": "thickness"}


def inches(text: str) -> float:
    """"4" → 4, "1 1/2" → 1.5. Pure; `text` is an _INCHES group."""
    whole, _, frac = text.partition(" ")
    num, _, den = frac.partition("/")
    return int(whole) + (int(num) / int(den) if frac else 0)


def readings(text: str) -> list[tuple[str, str, float, str, int, int]]:
    """(kind, element, value, printed, start, end) for every value printed right
    beside its element in this text. Pure."""
    upper = _upper(text)
    out = []
    for key, rx in _STRENGTH.items():
        for m in rx.finditer(upper):
            value = float(m[2].replace(",", ""))
            if m[3] or not 2500 <= value <= 10000:
                continue
            if _MASONRY.search(upper, max(0, m.start() - 20), m.start()):
                continue
            element = f"{key} ({m[1].lower()})" if m[1] else key
            out.append(("strength", element, value, f"{m[2]} PSI", m.start(), m.end()))
    for kind, element, rx, low, high in (
        ("pad", "housekeeping pads", _PAD_BEFORE, 2, 12),
        ("pad", "housekeeping pads", _PAD_AFTER, 2, 12),
        ("insulation", "insulation under slab", _UNDER_SLAB, 0.5, 8),
        ("insulation", "slab edge insulation", _SLAB_EDGE, 0.5, 8),
    ):
        for m in rx.finditer(upper):
            value = inches(" ".join(m[1].split()))
            if not low <= value <= high or _LIMIT_AFTER.match(upper, m.end()):
                continue
            # A limit printed between the value and the name ("6\" MIN. PAD") is caught by the pattern itself.
            out.append((kind, element, value, f'{" ".join(m[1].split())}"', m.start(), m.end()))
    return out


def element_value_conflicts(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    seen: dict[tuple[str, str], list] = {}
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None or not page.sheet_number or chunk.ocr:
            continue
        for kind, element, value, printed, start, end in readings(chunk.text):
            quote = " ".join(chunk.text[max(0, start - 30):end + 10].split())
            seen.setdefault((kind, element), []).append((page, chunk, value, printed, quote))

    findings: list[Finding] = []
    notes: list[str] = []
    for (kind, element), rows in sorted(seen.items()):
        diff = MIN_DIFF[kind]
        per_sheet: dict[str, set[float]] = {}
        for page, _, value, *_ in rows:
            per_sheet.setdefault(page.id, set()).add(value)
        if any(max(v) - min(v) >= diff for v in per_sheet.values()):
            continue  # one sheet with two values: the project has several of these
        groups: list[list] = []
        for row in sorted(rows, key=lambda r: r[2]):
            if groups and row[2] - groups[-1][0][2] < diff:
                groups[-1].append(row)
            else:
                groups.append([row])
        if len(groups) != 2:
            continue
        pair = next(((x, y) for x in groups[0] for y in groups[1]
                     if kind not in CROSS_DISCIPLINE or (x[0].discipline and y[0].discipline
                                                         and x[0].discipline != y[0].discipline)), None)
        if pair is None:
            continue
        (p1, c1, _, v1, q1), (p2, c2, _, v2, q2) = pair
        what = WHAT[kind]
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, kind, element),
            confidence="medium",
            subject=f"{element.capitalize()} {what}: {v1} on {p1.sheet_number}, {v2} on {p2.sheet_number}",
            question=(
                f"{p1.sheet_number} gives the {element} {what} as {v1} (\"{q1}\") and {p2.sheet_number} as {v2} "
                f"(\"{q2}\"). Please confirm the {what} of the {element}."
            ),
            evidence=[_evidence(p1, c1, q1, term=v1), _evidence(p2, c2, q2, term=v2)],
            facts={"element": element, "kind": kind, "values": [v1, v2],
                   "sheets": [p1.sheet_number, p2.sheet_number]},
        ))
    return _cap(CHECK, findings, notes), notes
