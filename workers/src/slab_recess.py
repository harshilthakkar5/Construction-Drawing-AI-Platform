"""A recessed slab the architect labels at a place where no structural plan says
anything about the slab's level. Text and grid positions only, no model.

Built from Madison 9358, where the two agree: A1.1B "RECESSED SLAB AT W.I.C. AND
W.I.F. SEE STRUCTURAL" and, at the same place, S1.1B "T/SLAB= 99' - 4\"".

Slab on grade only: a first-floor plan against the foundation plan, in a set that
names no basement. Only a label inside the plan's grid counts: a keynote list beside the plan often
carries notes no bubble uses (8027 A101 note 34). Structure has answered when any
of its plans prints a slab level or a recess near the place, or when any of its
notes takes up recesses at all ("DEPRESSED AREAS: SEE ARCH"), unless the
architect's label sends the reader back to structural.
"""

from __future__ import annotations

import collections
import re
import statistics

CHECK = "slab_recess_not_structural"
_WORD = r"(?:RECESS(?:ED)?|DEPRESS(?:ED|ION)|LOWERED)"
LABEL = re.compile(rf"\b{_WORD}\s+(?:IN\s+)?(?:THE\s+)?(?:CONC(?:RETE)?\.?\s+)?(?:SLAB|FLOOR)\b"
                   rf"|\b(?:SLAB|FLOOR)\s+{_WORD}\b", re.I)
_NUMBERED = re.compile(r"\s*\d{1,3}[.)]?\s")
_STRUCT = re.compile(r"\bSTRUCT", re.I)
_SAID = re.compile(r"\b(?:RECESS|DEPRESS)", re.I)
_SLAB = re.compile(r"\b(?:RECESS|DEPRESS|LOWERED|DROP|STEP)|\bT\s*[./]?\s*(?:O\s*[./]?\s*)?(?:SLAB|CONC)", re.I)
_STEP = re.compile(r"\s*\d{1,2}(?:\s*\d/\d)?\s*\"\s*")          # a step's height on its symbol: 8"
_BASEMENT = re.compile(r"\b(?:BASEMENT|LOWER LEVEL|GARDEN LEVEL|LEVEL [BP]\d|P\d LEVEL)\b", re.I)
_PLAN = re.compile(r"^(?!.*\b(?:SEE|REFER|PER)\b).*\bPLAN\b", re.I)
_HEIGHT = re.compile(r"(-\s*)?(\d+)'\s*-?\s*(\d{1,2})")
_TOP = re.compile(r"\b(?:T\s*[./]?\s*(?:O\s*[./]?\s*)?|TOP OF )SLAB\b", re.I)
_OTHER = re.compile(r"\b(?:TW|TF|TL|T\s*[./]?\s*(?:O\s*[./]?\s*)?(?:WALL|FTG|FOOTING|LEDGE|PIER))\b", re.I)
RECESS_FT = 1.0                 # walk-ins, showers and mats: 1-12 in. below the slab; a footing is lower
NEAR_FT = 20.0                  # a label sits in or beside the room it is about
NOTE_PT = 60.0                  # the label's own lines below its first


def on_grade(lines) -> bool:
    """The plan titles among a sheet's lines name the first floor and no other. Pure."""
    from slab_openings import floor_of

    return {f for t in lines if len(t) < 60 and _PLAN.match(t) for f in [floor_of(t)] if f} == {"LEVEL 1"}


def heights(text: str) -> list[float]:
    """Feet, for every feet-and-inches value in the text. Pure."""
    return [(-1 if sign else 1) * (int(ft) + int(inch) / 12) for sign, ft, inch in _HEIGHT.findall(text)]


def answers(text: str, level: float) -> bool:
    """The text says something about the slab's level. `level`: the sheet's own
    slab level. Pure."""
    return bool(_SLAB.search(text) or _STEP.fullmatch(text)
                or not _OTHER.search(text) and any(abs(h - level) <= RECESS_FT for h in heights(text)))


def slab_level(texts) -> float | None:
    """The slab level a sheet prints most ("TOP OF SLAB = 100' - 0\""). Pure."""
    found = [h for t in texts if _TOP.search(t) for h in heights(t)]
    return collections.Counter(found).most_common(1)[0][0] if found else None


def placed(at, here, there, ppf_here: float, ppf_there: float):
    """A point of one plan on another by their same-named grid lines, or None.
    `here`, `there`: ({label: x}, {label: y}). Pure."""
    out = []
    for v, a, b in zip(at, here, there):
        to = [b[k] + (v - a[k]) * ppf_there / ppf_here for k in a if k in b]
        if len(to) < 2:
            return None
        m = statistics.median(to)
        if sum(abs(t - m) <= ppf_there for t in to) < max(2, 0.8 * len(to)):
            return None
        out.append(m)
    return out[0], out[1]


def inside(at, grid) -> bool:
    return all(min(lines.values()) <= v <= max(lines.values()) for v, lines in zip(at, grid))


def _mid(r):
    return (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """slab_recess_not_structural findings, one per labelled place. `every`: the
    project's pages, whose structural plans may answer."""
    import plan_match
    from pier_geometry import text_lines
    from rfi_checks import Finding, fingerprint, normalize, page_label
    from footing_removal import foundation_plan
    from slab_openings import _evidence, _grid
    from tag_lengths import near_grid

    said = collections.defaultdict(str)
    for c in chunks:
        said[c.page_id] += "\n" + c.text
    rows = every or pages
    plans = [r for r in rows if r.discipline == "structural" and r.sheet_kind in (None, "plan", "other")]
    noted = any(_SAID.search(said[r.id]) for r in rows if r.discipline == "structural")
    out, notes = [], []
    if any(_BASEMENT.search(said[r.id]) for r in rows if r.discipline in ("structural", "architectural")):
        return out, notes

    def read(row):
        page = open_page(row.document_id, row.page_number)
        scales = plan_match.page_scales(page) if page is not None else None
        grid = _grid(page) if scales else ({}, {})
        return (page, min(scales), grid) if all(len(g) >= 2 for g in grid) else None

    for row in pages:
        if row.discipline not in ("architectural", "other") or row.sheet_kind not in ("plan", "enlarged_plan") \
                or not LABEL.search(said[row.id]):
            continue
        try:
            got = read(row)
            if not got:
                continue
            page, ppf, grid = got
            lines = [(t, r) for t, r, _ in text_lines(page)]
            for text, r in lines if on_grade(t for t, _ in lines) else []:
                if not LABEL.search(text) or _NUMBERED.match(text) or not inside(_mid(r), grid):
                    continue
                label = " ".join([text.strip()] + [t.strip() for t, b in sorted(lines, key=lambda l: l[1].y0)
                                                   if r.y0 < b.y0 <= r.y0 + NOTE_PT and abs(b.x0 - r.x0) <= 5])
                if noted and not _STRUCT.search(label):
                    continue
                looked = None
                for s in plans:
                    other = read(s)
                    at = other and placed(_mid(r), grid, other[2], ppf, other[1])
                    if not at or not inside(at, other[2]) or not foundation_plan(s, other[0]):
                        continue
                    printed = text_lines(other[0])
                    level = slab_level(t for t, _, _ in printed)
                    if level is None:  # it gives no slab level anywhere: nothing to compare
                        continue
                    if any(answers(t, level) and max(b.x0 - at[0], at[0] - b.x1, b.y0 - at[1], at[1] - b.y1) <= NEAR_FT * other[1]
                           for t, b, _ in printed):
                        looked = None
                        break
                    looked = looked or (s, other, at)
                if not looked:
                    continue
                s, (sheet, scale, _), (x, y) = looked
                grid_at = near_grid(_mid(r), *grid)
                pad = NEAR_FT / 2 * scale
                out.append(Finding(
                    check_type=CHECK,
                    fingerprint=fingerprint(CHECK, normalize(row.sheet_number or str(row.page_number)), str(grid_at)),
                    confidence="medium",
                    subject=f"Recessed slab near {grid_at} on {page_label(row)} not on the structural plan"[:120],
                    question=(f"{page_label(row)} notes \"{label[:110]}\" near grid {grid_at}. {page_label(s)} gives no recess "
                              f"or slab elevation there. Is the slab recessed, and what are its depth and extents?"),
                    evidence=[_evidence(row, page, (r.x0, r.y0, r.x1, r.y1), ppf, label[:200], "finding"),
                              _evidence(s, sheet, (x - pad, y - pad, x + pad, y + pad), scale,
                                        "no recess or slab elevation printed here", "context")],
                    facts={"plan": page_label(row), "structural": page_label(s), "grid": str(grid_at)},
                ))
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Slab recesses on {page_label(row)}: could not read the drawing ({type(exc).__name__})")
    return out, notes
