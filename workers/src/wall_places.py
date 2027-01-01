"""One wall dimensioned from the same grid line at two different distances, on a
structural plan and on an architectural one. Read off both drawings, no model.

VA Salem ICU: S100 puts the new stair's 8" block wall 5'-9 1/2" from grid Q and
AE901 puts it 6'-8 5/8" from Q, so the foundation is 11" off the wall it carries.

A wall counts only where its sheet PRINTS the distance: a length whose own half
either side of its text, at the printed scale, lands on the grid line and on the
wall's face. The two sheets need no common scale and no lining up: everything is
measured from the named grid line, and along the wall from a crossing one. It is
the same wall when thickness, side of the grid line and extent agree. Nothing is
said when any plan of the other discipline also draws such a wall where this one
has it, or this discipline draws one where the other does: then they are two
walls, not one. An architect's finish and cavity are other layers, so only walls
of the structural wall's own thickness are compared.
"""

from __future__ import annotations

import bisect
import collections
import re

import fitz

CHECK = "wall_place_conflict"
TOL_PT = 1.6                     # text centre, bubble and face read to this
ALONG_FT = 25.0                  # a dimension string sits this close to the end of its wall
MIN_PPF = 5.0                    # a site plan draws no wall thickness
MIN_FT, MAX_FT = 1.0, 60.0
SAME_IN = 2.0                    # the other sheet has the wall here too
MIN_OFF_IN, MAX_OFF_IN = 3.0, 24.0  # further off it is another wall
THICK_IN = 0.9
LABEL = re.compile(r"\d{1,2}(?:\.\d{1,2})?|[A-Z]{1,2}(?:\.\d{1,2})?|[A-Z]{1,2}\d(?:\.\d)?")
_LENGTH = re.compile(r"\d+'\s*-?\s*\d+(?:\s+\d/\d+)?\s*\"|\d+'(?!\s*-?\s*\d)")

# axis 0: along x. A wall is wall_layout's: (axis it runs along, near face, far face, from, to, line weight).


def joined(lines):
    """Pieces of one line that touch, as one line. Pure."""
    out = ([], [])
    for axis in (0, 1):
        rows = collections.defaultdict(list)
        for at, a, b, w in lines[axis]:
            rows[round(at * 4)].append((a, b, at, w))
        for pieces in rows.values():
            pieces.sort()
            a, b, at, w = pieces[0]
            for c, d, at2, w2 in pieces[1:]:
                if c <= b + 0.6:
                    b, w = max(b, d), max(w, w2)
                else:
                    out[axis].append((at, a, b, w))
                    a, b, at, w = c, d, at2, w2
            out[axis].append((at, a, b, w))
    return out


def _lengths(page) -> list[tuple[float, float, float, int, str]]:
    """(inches, centre x, centre y, axis, text) in display space. One text line
    may hold a whole string of dimensions ("6'-0 1/8\" 24'-9 1/8\"")."""
    from rfi_review import parse_length

    lines = collections.defaultdict(list)
    for w in page.get_text("words"):
        lines[w[5], w[6]].append(w)
    out = []
    for words in lines.values():
        words.sort(key=lambda w: w[7])
        text, spans = "", []
        for w in words:
            spans.append((len(text), len(text) + len(w[4]), w))
            text += w[4] + " "
        for m in _LENGTH.finditer(text):
            inches = parse_length(m.group())
            if not inches or not MIN_FT <= inches / 12 <= MAX_FT:
                continue
            mine = [w for a, b, w in spans if a < m.end() and b > m.start()]
            box = fitz.Rect(min(w[0] for w in mine), min(w[1] for w in mine),
                            max(w[2] for w in mine), max(w[3] for w in mine)) * page.rotation_matrix
            out.append((inches, (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2, 0 if box.width >= box.height else 1, m.group()))
    return out


def axes_of(bubbles) -> dict[str, set[int]]:
    """{label: the axes its bubble stands in a row along}. Pure."""
    out: dict[str, set[int]] = collections.defaultdict(set)
    for label, *at in bubbles:
        for other, *to in bubbles:
            for axis in (0, 1):
                if other != label and abs(at[1 - axis] - to[1 - axis]) < 1.5:
                    out[label].add(axis)
    return out


def _sheet(bubbles, lengths, lines, scales) -> dict:
    """One sheet, ready to compare. Pure."""
    import wall_layout

    rows = axes_of(bubbles)
    sheet = {"bubbles": bubbles, "walls": {}, "crossing": {
        axis: {b[0] for b in bubbles if axis in (rows.get(b[0]) or (0, 1))} for axis in (0, 1)}}
    lines = joined(lines)
    for ppf in (s for s in scales if s >= MIN_PPF):
        walls = wall_layout.walls_of(lines, ppf, 2.0)
        sheet["walls"][ppf] = [sorted(w for w in walls if w[0] == 1 - axis) for axis in (0, 1)]
    sheet["placed"] = _placed(sheet, lengths)
    return sheet


def _placed(sheet, lengths) -> list[dict]:
    """Every wall a printed length runs to from a named grid line. Pure."""
    out = []
    for ppf, by_axis in sheet["walls"].items():
        faces = [sorted((w[i], w) for w in by_axis[axis] for i in (1, 2)) for axis in (0, 1)]
        for inches, *at, axis, text in lengths:
            half, here, beside = inches / 24 * ppf, at[axis], at[1 - axis]
            lines = [(b[1 + axis], abs(b[2 - axis] - beside), b[0]) for b in sheet["bubbles"] if b[0] in sheet["crossing"][axis]]
            for side in (1, -1):
                near = [b for b in lines if abs(here - side * half - b[0]) <= TOL_PT]
                end = here + side * half
                # Grid line to grid line is a bay; a wall face on that line is there by chance.
                if not near or any(abs(b[0] - end) <= TOL_PT for b in lines):
                    continue
                grid, _, label = min(near, key=lambda b: b[1])  # two views may name one place twice
                for _, w in faces[axis][bisect.bisect_left(faces[axis], (end - TOL_PT,)):bisect.bisect_right(faces[axis], (end + TOL_PT,))]:
                    if max(w[3] - beside, beside - w[4]) <= ALONG_FT * ppf:
                        out.append({"grid": label, "axis": axis, "side": side, "text": text, "ppf": ppf, "wall": w, "line": grid,
                                    "at": tuple(at), "off": _off(w, grid, side, ppf)})
    return out


def _off(w, grid: float, side: int, ppf: float) -> tuple[float, float]:
    """The wall's two faces, inches from the grid line on that side of it. Pure."""
    a, b = sorted((v - grid) / ppf * 12 * side for v in w[1:3])
    return a, b


def _extent(sheet, w, ppf: float, label: str) -> tuple[float, float]:
    """The wall's ends, feet from the crossing grid line `label` nearest it. Pure."""
    along, across = w[0], (w[1] + w[2]) / 2
    at = min((b for b in sheet["bubbles"] if b[0] == label),
             key=lambda b: abs(b[1 + along] - (w[3] + w[4]) / 2) + abs(b[2 - along] - across))[1 + along]
    return (w[3] - at) / ppf, (w[4] - at) / ppf


def _beside(a, hit, b, w, ppf: float, labels) -> bool:
    """The two walls stand along the same stretch, by some crossing line both sheets name. Pure."""
    for label in labels:
        p, q = _extent(a, hit["wall"], hit["ppf"], label), _extent(b, w, ppf, label)
        if min(p[1], q[1]) - max(p[0], q[0]) >= 0.5 * min(p[1] - p[0], q[1] - q[0]):
            return True
    return False


def _crossing(a, b, axis: int, grid: str) -> set[str]:
    return {v for v in a["crossing"][1 - axis] & b["crossing"][1 - axis] if v != grid}


def drawn_there(a, hit, b) -> bool:
    """Sheet b draws such a wall where `hit` of sheet a has it. Pure."""
    axis, side, (lo, hi) = hit["axis"], hit["side"], hit["off"]
    labels = _crossing(a, b, axis, hit["grid"])
    grids = [v[1 + axis] for v in b["bubbles"] if v[0] == hit["grid"]] if labels else []
    for ppf, by_axis in b["walls"].items():
        for grid in grids:
            for w in by_axis[axis]:
                near, far = _off(w, grid, side, ppf)
                if abs(near - lo) <= SAME_IN and abs((far - near) - (hi - lo)) <= 1.5 and _beside(a, hit, b, w, ppf, labels):
                    return True
    return False


def moved(a, hit, b) -> dict | None:
    """The wall of `hit` as sheet b dimensions it from the same grid line, a little
    way off; the one of the nearest thickness. Pure."""
    labels = _crossing(a, b, hit["axis"], hit["grid"])
    thick = lambda h: h["off"][1] - h["off"][0]
    found = [h for h in b["placed"] if (h["grid"], h["axis"], h["side"]) == (hit["grid"], hit["axis"], hit["side"])
             and abs(thick(h) - thick(hit)) <= THICK_IN and MIN_OFF_IN <= abs(h["off"][0] - hit["off"][0]) <= MAX_OFF_IN
             and _beside(a, hit, b, h["wall"], h["ppf"], labels)]
    return min(found, key=lambda h: abs(thick(h) - thick(hit)), default=None)


def _read(page) -> dict | None:
    import grid
    import page_memo
    import plan_match
    import wall_layout

    def compute():
        scales = [s for s in plan_match.page_scales(page) if s >= MIN_PPF]
        bubbles = [b for b in grid.single_bubbles(page) if LABEL.fullmatch(b[0])] if scales else []
        lengths = _lengths(page) if len(bubbles) >= 2 else []
        return _sheet(bubbles, lengths, wall_layout._read(page)["lines"], scales) if lengths else {}

    return page_memo.memo("wall_places@1", page, compute) or None


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """wall_place_conflict findings, one per structural sheet and grid line. `every`
    holds the plans that are not reviewed, any of which may draw the wall."""
    from base_plates import _plans
    from rfi_checks import Finding, fingerprint, normalize, page_label
    from slab_openings import _evidence, floor_of

    def plans(rows, discipline):
        return [p for p in rows if p.discipline == discipline and p.sheet_number and p.sheet_kind in (None, "plan", "enlarged_plan", "other")]

    notes: list[str] = []
    sheets: dict[str, dict | None] = {}

    def read(row):
        if row.id not in sheets:
            sheets[row.id] = None
            try:
                page = open_page(row.document_id, row.page_number)
                sheets[row.id] = _read(page) if page is not None else None
            except Exception as exc:  # one unreadable drawing is a note, never a failed scan
                notes.append(f"Wall places on {page_label(row)}: could not read the drawing ({type(exc).__name__})")
        return sheets[row.id]

    def box(hit):
        """From the grid line to the wall, at the dimension."""
        ends = sorted((hit["line"], *hit["wall"][1:3]))
        at = hit["at"][1 - hit["axis"]]
        return (ends[0], at, ends[-1], at) if hit["axis"] == 0 else (at, ends[0], at, ends[-1])

    said = collections.defaultdict(str)
    for c in chunks:
        said[c.page_id] += "\n" + c.text.upper()
    out, reported = [], set()
    others = every or pages
    for s in plans(pages, "structural"):
        sheet = read(s) if "FRAMING" not in _plans(said[s.id]) else None
        for hit in sheet["placed"] if sheet else []:
            key = (normalize(s.sheet_number), hit["grid"], hit["text"])
            if key in reported:
                continue
            floor = floor_of(s.region_text)
            pairs = []
            for a in plans(pages, "architectural"):
                if (other := read(a)) and (not floor or floor_of(a.region_text) in (None, floor)) and (there := moved(sheet, hit, other)):
                    pairs.append((a, other, there))
            if not pairs or any((o := read(p)) and drawn_there(sheet, hit, o) for p in plans(others, "architectural")):
                continue
            pairs = [(a, o, h) for a, o, h in pairs
                     if not any((q := read(p)) and drawn_there(o, h, q) for p in plans(others, "structural"))]
            if not pairs:
                continue
            reported.add(key)
            a, _, there = pairs[0]
            thick, apart = round(hit["off"][1] - hit["off"][0]), round(abs(there["off"][0] - hit["off"][0]))
            way = "further from" if there["off"][0] > hit["off"][0] else "nearer to"
            here, arch = page_label(s), page_label(a)
            out.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, key[0], normalize(a.sheet_number), hit["grid"], str(hit["side"]), str(round(hit["off"][0]))),
                confidence="medium",
                subject=f"Wall {_plain(hit['text'])} from grid {hit['grid']} on {here}, {_plain(there['text'])} on {arch}"[:120],
                question=(f"{here} dimensions a wall about {thick}\" thick {_plain(hit['text'])} from grid {hit['grid']}. {arch} "
                          f"dimensions it {_plain(there['text'])} from grid {hit['grid']} and draws it about {apart}\" {way} that line. "
                          f"Which location is correct?"),
                evidence=[_evidence(row, open_page(row.document_id, row.page_number), box(h), h["ppf"],
                                    f"wall {_plain(h['text'])} from grid {h['grid']}", "finding")
                          for row, h in [(s, hit), *((p, h) for p, _, h in pairs[:3])]],
                facts={"grid": hit["grid"], "structural": here, "architectural": arch,
                       "structuralDistance": _plain(hit["text"]), "architecturalDistance": _plain(there["text"]), "apartInches": apart},
            ))
    return out, notes


def _plain(text: str) -> str:
    return re.sub(r"'\s*-?\s*(?=\d)", "'-", " ".join(text.split())).replace(' "', '"')
