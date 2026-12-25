"""A concrete topping the architect hands to structural with another thickness, or
another material, than structural gives it. No model.

Built from two bid sets. Madison 9361: A0000-1's split slab assemblies dimension
"CONCRETE TOPPING, REFER TO STRUCTURAL" 4", and every framing plan calls the topping
3 1/2" (8" at the bus lanes, which both agree on). Madison 9782 Ops: A308 notes
"3\" GYPCRETE TOPPING, SEE STRUCTURAL PLANS" where S002 schedules a 3" bonded
concrete topping.

Only an architect's note that itself sends the reader to structural counts: that
is the same topping. The architect's thickness must differ from EVERY one the
structural sheets print. It is read from the note, or measured in the assembly
drawing: the leader's tip picks the layer between two level lines, and the one
dimension beside that layer must be true at a standard drawing scale. OCR text
never counts.
"""

from __future__ import annotations

import collections
import math
import re

CHECK = "topping_conflict"
MIN_DIFF_IN = 0.5
MIN_IN, MAX_IN = 1.5, 12.0
_IN = r"""(?<!['\d.])(?<!\d/)(?<!'\s)(?<!'-)(?<!'\s-\s)\b(\d{1,2}(?:[\s-]+\d/\d|\.\d)?)\s*["”]\s*"""
_CONC = r"(?:CONC(?:RETE|\.)?)"
_KIND = rf"(?:(?:THICK|THK\.?|BONDED|UNBONDED|NON-?COMPOSITE|COMPOSITE|LIGHT-?\s?WEIGHT|LT\.?\s?WT\.?|STRUCTURAL|MIN\.?|{_CONC})\s+)*"
# What structural calls it: "3 1/2" CONCRETE TOPPING SLAB", "3" BONDED CONCRETE TOPPING", "2" TOPPING".
_STRUCT = re.compile(rf"{_IN}{_KIND}TOPPING\b")
_STRUCT_CONC = re.compile(rf"\b(?:{_CONC}|BONDED)\s+TOPPING\b")
_SCHEDULED = re.compile(rf"{_IN}(?:(?:BONDED|{_CONC})\s+)+TOPPING\b")
_SEE = r"[\s,;:.-]*(?:SLAB[\s,;:.-]*)?(?:SEE|REFER(?:\s+TO)?|REF\.?|PER)\s+STRUCT"
NOTE = re.compile(rf"(?:{_IN})?{_KIND}{_CONC}\s+TOPPING\b{_SEE}")
_GYP = r"GYP(?:-?\s?CRETE|(?:SUM)?\s+(?:CONCRETE|CEMENT|UNDERLAYMENT|TOPPING))"
GYPSUM = re.compile(rf"(?:{_IN})?{_GYP}(?:\s+TOPPING)?\b{_SEE}")
# The assembly drawing.
_LABEL = re.compile(rf"^\s*{_CONC}\s+TOPPING\b", re.I)
SCALES_PPF = (216.0, 108.0, 72.0, 54.0, 36.0, 27.0, 18.0)   # 3" .. 1/4" = 1'-0"
ON_SCALE = 0.04
LEADER_GAP_PT = 10.0        # a leader starts this close to its note
JOIN_PT = 0.8
ARROW_PT = 10.0             # the drawn line may end where its arrowhead starts
MIN_LAYER_PT = 12.0         # thicker than an arrowhead, so its tip cannot be the next layer
LAYER_PT = 40.0             # a layer's edge is a level line at least this long
DIM_PT = 60.0               # the dimension stands this close to the layer's end


def inches(text: str) -> float:
    """"4" → 4, "3 1/2" → 3.5, "3.5" → 3.5. Pure."""
    import two_values

    return two_values.inches(" ".join(text.replace("-", " ").split()))


def leader_tips(label, segs) -> list[tuple[float, float]]:
    """Where the line running from a note (x0, y0, x1, y1) may end: each joint up to
    four pieces on (an arrowhead's side can read as one more piece), and an arrowhead
    past it. Pure."""
    x0, y0, x1, y1 = label
    ends = [((a[0], a[1]), (a[2], a[3])) for a in segs if abs(a[0] - a[2]) + abs(a[1] - a[3]) > 3]
    ends += [(b, a) for a, b in ends]
    at = [(a, b) for a, b in ends if y0 - 2 <= a[1] <= y1 + 2
          and min(abs(a[0] - x1), abs(a[0] - x0)) <= LEADER_GAP_PT and not x0 < b[0] < x1]
    tips = []
    for a, b in at:
        for _ in range(4):
            d = math.dist(a, b)
            tips += [b, (b[0] + (b[0] - a[0]) / d * ARROW_PT, b[1] + (b[1] - a[1]) / d * ARROW_PT)]
            on = [q for p, q in ends if math.dist(p, b) <= JOIN_PT and math.dist(q, a) > 2 * JOIN_PT and math.dist(p, q) > 12]
            if len(on) != 1:
                break
            a, b = b, on[0]
    return tips


def layer(tip, segs) -> tuple[float, float, float, float] | None:
    """(left, top, right, bottom) of the layer a leader's tip touches: the nearest
    level lines at or above it, and below. Pure."""
    x, y = tip
    level = [(min(a[0], a[2]), (a[1] + a[3]) / 2, max(a[0], a[2])) for a in segs
             if abs(a[1] - a[3]) < 0.3 and abs(a[0] - a[2]) >= LAYER_PT and min(a[0], a[2]) <= x <= max(a[0], a[2])]
    top = max((s for s in level if s[1] <= y + 2), key=lambda s: s[1], default=None)
    under = min((s for s in level if top and s[1] > top[1] + 4), key=lambda s: s[1], default=None)
    return (top[0], top[1], top[2], under[1]) if under and under[1] - top[1] >= MIN_LAYER_PT else None


def measured(box, dims) -> tuple[float, tuple] | None:
    """(inches, its rect) of the one upright dimension beside a layer that is true at a
    standard scale. `dims`: (inches, rect). Pure."""
    left, top, right, bottom = box
    near = [(v, r) for v, r in dims if top <= (r[1] + r[3]) / 2 <= bottom
            and min(abs((r[0] + r[2]) / 2 - left), abs((r[0] + r[2]) / 2 - right)) <= DIM_PT]
    if len(near) != 1:
        return None
    ppf = (bottom - top) / near[0][0] * 12
    return near[0] if any(abs(ppf / s - 1) <= ON_SCALE for s in SCALES_PPF) else None


def _drawn(page) -> list[tuple[float, str, tuple]]:
    """(inches, printed, display box) for each dimensioned concrete topping of a sheet's
    assembly drawings whose note goes on to STRUCTURAL."""
    from rfi_review import parse_length
    from review_aids import _display_lines
    from slab_openings import _segs

    lines = _display_lines(page)
    labels = [(t, r) for t, r, _ in lines if _LABEL.match(t)]
    labels = [r for t, r in labels if NOTE.search(" ".join([t] + [u for u, b, _ in sorted(lines, key=lambda l: l[1].y0)
                                                                 if r.y0 < b.y0 <= r.y1 + r.height and abs(b.x0 - r.x0) <= 5]).upper())]
    if not labels:
        return []
    dims = [(v, tuple(r), t) for t, r, vertical in lines if vertical for v in [parse_length(t)] if v and MIN_IN <= v <= MAX_IN]
    segs = _segs(page)
    out = []
    for r in labels:
        read = {}
        for tip in leader_tips(tuple(r), segs):
            box = layer(tip, segs)
            got = box and measured(box, [d[:2] for d in dims])
            if got:
                read[got] = (min(r.x0, got[1][0]), min(r.y0, box[1]), min(box[2], tip[0] + LAYER_PT), box[3])
        if len(read) == 1:  # two layers' dimensions: the leader was not followed
            ((v, at), box), = read.items()
            out.append((v, next(t for _, b, t in dims if b == at).strip(), box))
    return out


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """topping_conflict findings, one per disagreeing value. `every`: the project's pages;
    a finding is kept when either side of it is on a sheet in `pages`."""
    from rfi_checks import Finding, _evidence, _quote, _upper, fingerprint, page_label
    from slab_openings import _evidence as _box_evidence

    rows = {r.id: r for r in every or pages}
    mine = {r.id for r in pages}
    struct = collections.defaultdict(list)     # inches → [(sheet, evidence, printed)]
    concrete, gypsum = [], False               # [(sheet, evidence)], those giving a thickness first
    arch = collections.defaultdict(list)       # inches or "gypsum" → [(sheet, evidence, printed)]
    drawn = {}
    for c in chunks:
        row = rows.get(c.page_id)
        if row is None or c.ocr or row.discipline not in ("structural", "architectural"):
            continue
        upper = _upper(c.text)
        if "TOPPING" not in upper and "GYP" not in upper:
            continue

        def seen(m, value=False):
            term = c.text[m.start(1):m.end(1)] + '"' if value else c.text[m.start():m.end()].split("\n")[0].strip()
            return row, _evidence(row, c, _quote(c.text, m.start(), m.end()), term=term), term

        if row.discipline == "structural":
            gypsum = gypsum or bool(re.search(_GYP, upper))
            for m in _STRUCT.finditer(upper):
                struct[inches(m[1])].append(seen(m, True))
            concrete += [seen(m) for m in _STRUCT_CONC.finditer(upper)]
            concrete[:0] = [seen(m) for m in _SCHEDULED.finditer(upper)]
            continue
        arch["gypsum"] += [seen(m) for m in GYPSUM.finditer(upper)]
        for m in NOTE.finditer(upper):
            if m[1]:
                arch[inches(m[1])].append(seen(m, True))
            else:
                drawn[row.id] = row
    notes: list[str] = []
    for row in drawn.values() if struct else ():
        try:
            page = open_page(row.document_id, row.page_number)
            for v, printed, box in _drawn(page) if page is not None else ():
                quote = f"concrete topping dimensioned {printed}, refer to structural"
                arch[v].append((row, _box_evidence(row, page, box, 0, quote, "finding"), printed))
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Toppings on {page_label(row)}: could not read the drawing ({type(exc).__name__})")

    def read(sheets):
        return any(s[0].id in mine for s in sheets)

    def finding(key, at, theirs, subject, question, facts):
        out.append(Finding(check_type=CHECK, fingerprint=fingerprint(CHECK, key), confidence="medium", subject=subject[:120],
                           question=question, evidence=[s[1] for s in at[:3]] + [theirs[1]], facts=facts))

    out: list = []
    given = " and ".join(struct[v][0][2] for v in sorted(struct))
    for v in sorted(k for k in arch if k != "gypsum"):
        if not struct or min(abs(v - s) for s in struct) < MIN_DIFF_IN:
            continue
        near = struct[min(struct, key=lambda s: abs(s - v))]
        if not read(arch[v] + near):
            continue
        row, _, printed = arch[v][0]
        theirs = next((s for s in near if s[0].id in mine), near[0])
        finding(f"{v:g}", arch[v], theirs, f"Concrete topping {printed} on {page_label(row)}; structural gives {given}",
                f"{page_label(row)} gives the concrete topping as {printed} and refers to structural for it. The structural drawings "
                f"give the topping as {given} (\"{theirs[1]['quote'][:80]}\" on {page_label(theirs[0])}). Which topping thickness is required?",
                {"thickness": printed, "structural": given})
    at = arch.get("gypsum") or []
    if at and concrete and not gypsum and read(at + concrete):
        row, theirs = at[0][0], concrete[0]
        finding("GYPSUM", at, theirs, f"Gypsum topping on {page_label(row)}; structural calls for a concrete topping",
                f"{page_label(row)} notes \"{at[0][1]['quote'][:90]}\". The structural drawings call for a concrete topping "
                f"(\"{theirs[1]['quote'][:80]}\" on {page_label(theirs[0])}) and mention no gypsum topping. Which topping material is required?",
                {"architectural": "gypsum", "structural": "concrete"})
    return out, notes
