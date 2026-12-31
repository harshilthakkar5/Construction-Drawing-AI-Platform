"""Check: one concrete element given two different values on two sheets — no model.

The commonest real concrete RFI is the same element printed twice and disagreeing.
Port Authority PAT-784.219's bidders asked: trench drain concrete 4000 psi on S100
and 5000 psi on C706; housekeeping pads 6" on the architectural sections and 4" on
the structural detail; slab insulation 2" on S403 and 4" elsewhere. This reads three
such values — concrete strength, housekeeping/equipment pad and mat thickness, insulation
under or at the edge of a slab, the layers under it, what a site retaining wall is built of, the
finish of exposed block walls, the soil treatment under walks — and asks when one element gets two.

Pure: pages and chunks in, findings out. Precision over recall:
  * a value counts only printed right beside the element's own name
    ("FOOTINGS 3000 PSI", "SLAB-ON-GROUND (F'C=4,000 PSI)", "6\" HOUSEKEEPING PAD");
    a table whose columns read out of order gives no reading, never a wrong one;
  * INTERIOR / EXTERIOR beside the element makes it another element;
  * a MIN or MAX is a limit, masonry and grout strengths are not concrete, OCR
    text never counts;
  * a sheet printing two values for one element means the project has several,
    and that element is left alone — so are three or more values, and a pad, mat
    or insulation one discipline prints two ways;
  * the two values come from two different sheets, and for a pad or insulation
    from two DISCIPLINES: one engineer printing 4" at a vault pad on the foundation
    plan and 6" under the mezzanine units (9782 Ops S101A, S201) is drawing two pads.
Measured over six bid sets (~800 sheets): every element printed twice agrees,
so it fires nowhere; its positive cases are tests.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint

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
    "mat foundation": r"(?:MAT|RAFT)\s+(?:FOUNDATIONS?|SLABS?|FOOTINGS?)",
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

# Under the slab (CE-02-01, -02, -04): the vapor retarder's mils, the granular base and the mud slab.
_VAPOR = re.compile(
    r"""(?<![\d.\-/])(\d{1,2})[\s-]*MILS?\.?\s+(?:THICK\s+)?(?:(?:CLASS\s+[ABC]|SHEET|REINFORCED|POLY[A-Z]*)\s+){0,3}"""
    r"""VAPOU?R\s+(?:RETARDER|BARRIER)\b"""
)
_FILL = r"(?:GRANULAR|DRAINAGE|AGGREGATE|GRAVEL|CRUSHED\s+(?:STONE|AGGREGATE|ROCK)|CLEAR\s+STONE|STONE)"
_BASE = re.compile(
    rf"""{_NOT_FEET}\b{_INCHES}\s*(?:(?:THICK|THK\.?|OF|LAYER|COMPACTED)\s+)*(?:{_FILL}(?:\s+(?:SUB[\s-]?)?(?:BASE|FILL|COURSE)\b)+|COMPACTED\s+FILL\b)"""
)
_MUD = re.compile(rf"""{_NOT_FEET}\b{_INCHES}\s*(?:THICK\s+|THK\.?\s+)?(?:CONC(?:RETE|\.)?\s+)?(?:MUD\s+(?:SLABS?|MATS?)|LEAN\s+CONCRETE|WORKING\s+SLABS?)\b""")
# A layer is the slab on grade's only when the slab, or the layer next to it, is named beside it;
# a roof or deck has a vapor retarder too, and a walk, stoop or drive its own base.
_ON_GRADE = re.compile(r"\b(?:SLABS?|S\.?O\.?G\.?|VAPOU?R|SUB[\s-]?(?:GRADE|BASE))\b")
_NOT_ON_GRADE = re.compile(r"\b(?:ROOF|ROOFING|DECK|CLT|TPO|EPDM|EXTERIOR|SIDEWALKS?|WALKS?|STOOPS?|PAV\w*|ASPHALT|APRONS?|DRIVE\w*|CURBS?|FOOTINGS?|TRENCH)\b")


def _under_slab(upper: str, start: int, end: int) -> bool:
    near = upper[max(0, start - 90):start] + " " + upper[end:end + 60]
    return bool(_ON_GRADE.search(near)) and not _NOT_ON_GRADE.search(near)


# A mat (CE-04-06) is dimensioned in inches or in feet: 48" or 4'-0".
_MAT = re.compile(
    r"""(?<![\d'])(?:(\d{1,2})\s*'\s*-?\s*)?\b(\d{1,3})\s*\"\s*(?:THICK|THK\.?|DEEP)?\s*(?:CONC(?:RETE|\.)?\s+)?"""
    r"""(?:MAT|RAFT)\s+(?:FOUNDATION|SLAB|FOOTING)\b"""
)

# Concrete on metal deck (CE-08-08-Q01): the deck and either the concrete over it
# ("3\" CONCRETE ON TOP OF 1.5VL20") or the TOTAL ("FOR A TOTAL OF 4.5\"").
# "6\" SLAB ON 1 1/2\" DECK" says neither — some mean the total, some the concrete
# above the flutes — so it is never read.
_NUM = r"""(\d{1,2}(?:\.\d{1,2}|\s+\d{1,2}/\d{1,2})?)"""
_DECK = re.compile(
    rf"""(?<![\d.]){_NUM}\s*\"\s*(?:\d{{1,2}}\s*GA\.?\s+)?"""
    r"""(?:(?:COMP(?:OSITE|\.)?|FLOOR|METAL|STEEL|FORM|GALV(?:ANIZED|\.)?)\s+)*DECK(?:ING)?\b"""
    rf"""|(?<![\d.]){_NUM}\s*VLI?\s*\d{{2}}\b"""
)
_TOPPING = re.compile(
    rf"""(?<![\d.'\-]){_NUM}\s*\"\s*(?:(?:NW|LW|N\.W\.|L\.W\.|NORMAL[\s-]*WEIGHT|LIGHT[\s-]*WEIGHT)\s+)?"""
    r"""(?:CONC(?:RETE|\.)?|TOPPING)(?:\s+(?:TOPPING|FILL))?\s+(?:ON|OVER)\s+(?:TOP\s+OF\s+)?(?:THE\s+|A\s+)?$"""
)
_TOTAL_BEFORE = re.compile(
    rf"""(?<![\d.'\-]){_NUM}\s*\"\s*(?:TOTAL|OVERALL)\s+(?:(?:CONC(?:RETE|\.)?|COMPOSITE|SLAB|THICKNESS|DEPTH)\s+)*"""
    r"""(?:ON|OVER)\s+(?:TOP\s+OF\s+)?(?:THE\s+|A\s+)?$"""
)
_TOTAL_AFTER = re.compile(
    r"""[\s,;(-]*(?:[A-Z.#]+\s+){0,6}?(?:TOTAL|OVERALL)\s+(?:(?:SLAB\s+)?(?:THICKNESS|DEPTH)\s+)?(?:OF\s+)?=?\s*"""
    rf"""{_NUM}\s*\"|\s*\(\s*{_NUM}\s*\"\s*(?:TOTAL|OVERALL)\b"""
)


def deck_readings(text: str) -> list[tuple[float, float | None, float | None, int, int]]:
    """(deck depth, concrete over the deck, stated total, start, end) per deck note
    that gives the concrete or the total. Pure; a note may wrap, so lines are joined."""
    flat = _upper(text).replace("\n", " ")
    out = []
    for d in _DECK.finditer(flat):
        deck = inches(" ".join((d[1] or d[2]).split()))
        if not 0.5 <= deck <= 4:
            continue
        top = _TOPPING.search(flat, max(0, d.start() - 90), d.start())
        before = _TOTAL_BEFORE.search(flat, max(0, d.start() - 90), d.start())
        after = _TOTAL_AFTER.match(flat, d.end())
        topping = inches(" ".join(top[1].split())) if top else None
        total_m = before or after
        total = inches(" ".join(next(g for g in total_m.groups() if g).split())) if total_m else None
        if topping is not None and not 1.5 <= topping <= 8:
            topping = None
        if total is not None and not 2.5 <= total <= 12:
            total = None
        if topping is None and total is None:
            continue
        start = min(m.start() for m in (d, top, before) if m)
        end = after.end() if after else d.end()
        out.append((deck, topping, total, start, end))
    return out


def _num(value: float) -> str:
    whole = int(value)
    frac = {0.25: " 1/4", 0.5: " 1/2", 0.75: " 3/4"}.get(round(value - whole, 2), "")
    return f'{whole}{frac}"' if frac or value == whole else f'{value:g}"'


# What a site retaining wall is built of (CE-04-12, CE-10-07): one sheet calls it concrete and sends the reader to
# the civil drawings, which detail a modular block wall (Madison 9086 A101 and C500; bidders asked).
_CONCRETE_WALL = re.compile(
    r"\b(CONC(?:RETE|\.)?|C\.?I\.?P\.?)\s+RETAINING\s+WALLS?[\s,:-]*(?:SEE|REFER\s+TO|RE:?|PER)\s+(?:THE\s+)?(?:CIVIL|LANDSCAPE|SITE)\b"
)
_BLOCK_WALL = re.compile(r"\b(MODULAR|SEGMENTAL|BLOCK)\s+(?:(?:BLOCK|CONC(?:RETE|\.)?|UNIT)\s+)*RETAINING\s+WALLS?\b")
_NOT_NEW_WALL = re.compile(r"\b(?:EX(?:IST(?:ING|\.)?)?|REMOVE|DEMO\w*|MODULAR|SEGMENTAL|BLOCK)\b[^\n]*$")

# The face of block walls left exposed (CE-07-06, CE-07-11): 9740's structural sheets call for glazed block and the
# architect's for burnished. Only the word on the block itself; a glazed door in a masonry wall is not one.
_BLOCK_FINISHES = ("GLAZED", "BURNISHED", "GROUND FACE", "SPLIT FACE")
_FINISH = r"(GLAZED|BURNISHED|GROUND[\s-]+FACE|SPLIT[\s-]+FACE)D?"
_BLOCK_FINISH = re.compile(
    rf"\b{_FINISH}\s+(?:CMU|CONC(?:RETE|\.)?\s+BLOCK|BLOCK)\b"
    rf"|\bCMU(?:\s+(?:WALLS?|SURFACES?|EXPOSED|TO|VIEW|ARE|SHALL|BE|UNITS?))*\s*-?\s*{_FINISH}\b"
)

# What is done to the soil under walks and flatwork (CE-10-01): the architect's site plan calls for lime
# stabilized subgrade under the sidewalks, the civil plan for chemical injection (Cooper ISD A100 / C104; bidders asked).
_SOIL = ("LIME STABILIZED", "CEMENT STABILIZED", "CHEMICAL INJECTION")
_FLATWORK = r"(?:SIDEWALKS?|FLATWORK)"
_SUBGRADE = re.compile(
    rf"\b{_FLATWORK}\b[^.;]{{0,60}}?\b(LIME|CEMENT)[\s-]+(?:STABILIZED|TREATED)\s+SUB[\s-]?GRADE\b"
    rf"|\b(LIME|CEMENT)[\s-]+(?:STABILIZED|TREATED)\s+SUB[\s-]?GRADE\s+(?:UNDER|BELOW|BENEATH|FOR|AT)\s+(?:ALL\s+)?{_FLATWORK}\b"
    rf"|\bCHEMICAL(?:LY)?[\s-]+INJECT(?:ION|ED)\s+(?:SUB[\s-]?GRADE\s+)?(?:UNDER|BELOW|BENEATH|FOR|AT)\s+(?:ALL\s+)?{_FLATWORK}\b"
)

# One strength for all the concrete, and a detail of weaker concrete: Weldon Spring S-001 "MINIMUM CONCRETE COMPRESSIVE
# STRENGTH SHALL BE 5,000 PSI IN 28 DAYS FOR ALL NORMAL WEIGHT CONCRETE", S-301 "4000 PSI CONCRETE / SLAB-ON-GRADE".
_ALL_CONCRETE = re.compile(
    r"\bCONC(?:RETE|\.)?\s+COMPRESSIVE\s+STRENGTH\b[^.;]{0,40}?\b(\d{1,2},?\d00)\s*PSI\b[^.;]{0,40}?\bFOR\s+ALL\s+"
    r"(?:(?:NORMAL[\s-]*WEIGHT|STRUCTURAL|CAST[\s-]IN[\s-]PLACE)\s+)*CONC(?:RETE|\.)?(?=\s*(?:[.;,]|$))"
)
_THIS_CONCRETE = re.compile(r"(?<![\d,])(\d{1,2},?\d00)\s*PSI\s+CONC(?:RETE|\.)?\b")

# Values closer than this are one value printed two ways.
MIN_DIFF = {"strength": 250.0, "pad": 1.0, "mat": 1.0, "vapor": 1.0, "base": 1.0, "mud": 1.0, "insulation": 0.5, "deck": 0.25, "wall": 1.0, "finish": 1.0, "soil": 1.0}
# A pad, insulation or slab printed differently by ONE engineer is usually two of them.
CROSS_DISCIPLINE = {"pad", "mat", "base", "mud", "insulation", "deck", "wall", "finish", "soil"}
WHAT = {"strength": "concrete strength", "pad": "thickness", "mat": "thickness", "vapor": "thickness", "base": "thickness",
        "mud": "thickness", "insulation": "thickness", "deck": "total thickness", "wall": "material", "finish": "finish", "soil": "treatment"}


def inches(text: str) -> float:
    """"4" → 4, "1 1/2" → 1.5, "4.5" → 4.5. Pure; `text` is an _INCHES or _NUM group."""
    if "." in text:
        return float(text)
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
        ("vapor", "vapor retarder under the slab", _VAPOR, 6, 30),
        ("base", "granular base under the slab", _BASE, 3, 24),
        ("mud", "mud slab", _MUD, 2, 12),
        ("insulation", "insulation under slab", _UNDER_SLAB, 0.5, 8),
        ("insulation", "slab edge insulation", _SLAB_EDGE, 0.5, 8),
    ):
        for m in rx.finditer(upper):
            value = inches(" ".join(m[1].split()))
            if not low <= value <= high or _LIMIT_AFTER.match(upper, m.end()):
                continue
            if kind in ("vapor", "base") and not _under_slab(upper, m.start(), m.end()):
                continue
            # A limit printed between the value and the name ("6\" MIN. PAD") is caught by the pattern itself.
            printed = f"{m[1]} mil" if kind == "vapor" else f'{" ".join(m[1].split())}"'
            out.append((kind, element, value, printed, m.start(), m.end()))
    for value, rx in ((1.0, _CONCRETE_WALL), (2.0, _BLOCK_WALL)):
        for m in rx.finditer(upper):
            if not _NOT_NEW_WALL.search(upper, max(0, m.start() - 40), m.start()):
                out.append(("wall", "retaining walls", value, m[1], m.start(), m.end()))
    for m in _BLOCK_FINISH.finditer(upper):
        name = " ".join(re.split(r"[\s-]+", m[1] or m[2]))
        out.append(("finish", "exposed block walls", float(_BLOCK_FINISHES.index(name)), name, m.start(), m.end()))
    for m in _SUBGRADE.finditer(upper):
        name = f"{m[1] or m[2]} STABILIZED" if m[1] or m[2] else "CHEMICAL INJECTION"
        out.append(("soil", "sidewalk and flatwork subgrade", float(_SOIL.index(name)), name, m.start(), m.end()))
    for m in _MAT.finditer(upper):
        value = int(m[1] or 0) * 12 + int(m[2])
        if 12 <= value <= 180:
            out.append(("mat", "mat foundation", float(value), f"{m[1]}'-{m[2]}\"" if m[1] else f'{m[2]}"', m.start(), m.end()))
    for deck, topping, total, start, end in deck_readings(text):
        if topping is not None and total is not None and abs(topping + deck - total) >= MIN_DIFF["deck"]:
            continue  # the note disagrees with itself: element_value_conflicts reports it alone
        value = total if total is not None else topping + deck
        out.append(("deck", f"slab on {_num(deck)} deck", value, _num(value), start, end))
    return out


def weaker_concrete(pages: list[Page], chunks: list[Chunk]) -> Finding | None:
    """A structural detail of weaker concrete than the structural notes give for ALL concrete. Pure."""
    structural = {p.id: p for p in pages if p.discipline == "structural" and p.sheet_number}
    text = [(structural[c.page_id], c, _upper(c.text)) for c in chunks if c.page_id in structural and not c.ocr]
    psi = lambda m: float(m[1].replace(",", ""))
    rules = [(p, c, m) for p, c, u in text for m in _ALL_CONCRETE.finditer(u)]
    if len({psi(m) for *_, m in rules}) != 1:
        return None
    p1, c1, rule = rules[0]
    weak = next(((p, c, m) for p, c, u in text for m in _THIS_CONCRETE.finditer(u)
                 if p.id != p1.id and 2500 <= psi(m) <= psi(rule) - MIN_DIFF["strength"]), None)
    if weak is None:
        return None
    p2, c2, m = weak
    q1, q2 = _quote(c1.text, rule.start(), rule.end()), _quote(c2.text, m.start(), m.end())
    return Finding(
        check_type=CHECK,
        fingerprint=fingerprint(CHECK, "strength", "all concrete"),
        confidence="medium",
        subject=f"Concrete strength: {rule[1]} PSI for all concrete on {p1.sheet_number}, {m[1]} PSI on {p2.sheet_number}",
        question=(f"{p1.sheet_number} gives {rule[1]} PSI for all concrete (\"{q1}\"), but {p2.sheet_number} calls for "
                  f"\"{q2}\". Please confirm the concrete strength for this work."),
        evidence=[_evidence(p1, c1, q1, term=f"{rule[1]} PSI"), _evidence(p2, c2, q2, term=f"{m[1]} PSI")],
        facts={"element": "all concrete", "kind": "strength", "values": [f"{rule[1]} PSI", f"{m[1]} PSI"],
               "sheets": [p1.sheet_number, p2.sheet_number]},
    )


def element_value_conflicts(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    seen: dict[tuple[str, str], list] = {}
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None or not page.sheet_number or chunk.ocr:
            continue
        for kind, element, value, printed, start, end in readings(chunk.text):
            if kind == "finish" and page.discipline not in ("structural", "architectural"):
                continue  # a cover sheet's legend lists finishes, it calls for none
            quote = _quote(chunk.text, start, end)
            seen.setdefault((kind, element), []).append((page, chunk, value, printed, quote))

    weaker = weaker_concrete(pages, chunks)
    findings: list[Finding] = [weaker] if weaker else []
    notes: list[str] = []
    sums: set[tuple] = set()
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None or not page.sheet_number or chunk.ocr:
            continue
        for deck, topping, total, start, end in deck_readings(chunk.text):
            if topping is None or total is None or abs(topping + deck - total) < MIN_DIFF["deck"]:
                continue
            key = (deck, topping, total)
            if key in sums:
                continue  # the same general note on every framing sheet is one finding
            sums.add(key)
            quote = _quote(chunk.text.replace("\n", " "), start, end)
            d, t, tot, real = _num(deck), _num(topping), _num(total), _num(topping + deck)
            findings.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, "deck-sum", d, t, tot),
                confidence="medium",
                subject=f"Slab on {d} deck: {t} concrete plus the deck is {real}, the note says {tot} total",
                question=(
                    f"{page.sheet_number} gives {t} of concrete on {d} deck and a total of {tot} "
                    f"(\"{quote}\"), but {t} plus {d} is {real}. Please confirm the concrete thickness "
                    f"and the total slab thickness."
                ),
                evidence=[_evidence(page, chunk, quote, term=tot)],
                facts={"element": f"slab on {d} deck", "kind": "deck", "values": [t, d, tot],
                       "sheets": [page.sheet_number]},
            ))
    for (kind, element), rows in sorted(seen.items()):
        diff = MIN_DIFF[kind]
        per_source: dict[str, set[float]] = {}
        for page, _, value, *_ in rows:
            source = page.discipline if kind in CROSS_DISCIPLINE and page.discipline else page.id
            per_source.setdefault(source, set()).add(value)
        if any(max(v) - min(v) >= diff for v in per_source.values()):
            continue  # one sheet, or one discipline, with two values: the project has several of these
        groups: list[list] = []
        for row in sorted(rows, key=lambda r: r[2]):
            if groups and row[2] - groups[-1][0][2] < diff:
                groups[-1].append(row)
            else:
                groups.append([row])
        if len(groups) != 2:
            continue
        # The shortest quotes: a wide text piece quotes half the sheet around the value.
        pair = min(((x, y) for x in groups[0] for y in groups[1]
                    if kind not in CROSS_DISCIPLINE or (x[0].discipline and y[0].discipline
                                                        and x[0].discipline != y[0].discipline)),
                   key=lambda p: len(p[0][4]) + len(p[1][4]), default=None)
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
