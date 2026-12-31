"""A wall the foundation plan labels EXISTING and also gives a new wall footing's
mark. Read off word positions and leader lines, no model.

Warner Park (Madison 9502) bidder Q33: S200 points EXISTING at the wall along
line EK and prints W24, a mark of the new wall footing schedule on S002, on the
same wall. Existing or new?

The label must be the bare EXISTING / EXISTING WALL: "NEW OPENING IN EXISTING WALL"
says what is new. Its leader must end within NEAR_FT of the mark. A wall whose
elevations are printed as existing (EX TF, EX TW) is described, and is not flagged.
"""

from __future__ import annotations

import math
import re

CHECK = "existing_wall_new_footing"
LABEL = re.compile(r"\(?(?:EXISTING|EXIST\.?)(?:\s+(?:FOUNDATION|CONC(?:RETE)?|CMU|MASONRY))?(?:\s+WALL)?\)?", re.I)
_GIVEN = re.compile(r"^\(?(?:EX\.?|EXIST(?:ING)?\.?|\(E\))\s*T\.?\s*[./]?\s*(?:O\.?\s*)?[WFL]", re.I)
START_PT = 14.0       # a leader starts this close to its label
JOIN_PT = 1.0         # its pieces meet
MIN_LEADER_PT = 10.0
NEAR_FT = 4.0


def _gap(p, r) -> float:
    return math.hypot(max(r[0] - p[0], 0, p[0] - r[2]), max(r[1] - p[1], 0, p[1] - r[3]))


def tips(box, lines) -> list[tuple[float, float]]:
    """Where the leaders of a label end: from beside its box, piece by piece (a stub,
    then a diagonal), to an end nothing continues. `lines`: ((x, y), (x, y)). Pure."""
    out = []
    ways = [(a, b) for a, b in lines] + [(b, a) for a, b in lines]
    for a, b in ways:
        if _gap(a, box) > START_PT or _gap(b, box) <= _gap(a, box):
            continue
        used, end = {(a, b), (b, a)}, b
        for _ in range(2):
            on = [(c, d) for c, d in ways if (c, d) not in used and math.dist(c, end) <= JOIN_PT
                  and math.dist(c, d) >= MIN_LEADER_PT and _gap(d, box) > _gap(end, box)]
            if len(on) != 1:
                break
            used |= {on[0], on[0][::-1]}
            end = on[0][1]
        if math.dist(a, end) >= MIN_LEADER_PT:
            out.append(end)
    return out


def flagged(lines, words, leaders, marks, ppf: float) -> list[tuple[str, tuple, str, tuple]]:
    """(label, its box, mark, the mark's box) for each EXISTING label whose leader
    ends at a scheduled wall footing's mark. `lines`: (text, box); `words`:
    (x0, y0, x1, y1, text). Pure."""
    out = []
    tags = [w for w in words if w[4] in marks]
    given = [r for t, r in lines if _GIVEN.search(t.strip())]
    for text, box in lines if tags else []:
        if not LABEL.fullmatch(" ".join(text.split())):
            continue
        # "EXISTING" over "FOOTING" (State Center S101) labels something else than a wall.
        under = [t for t, r in lines if 0 <= r[1] - box[1] and abs(r[1] - box[3]) <= (box[3] - box[1]) / 2
                 and r[0] < box[2] and r[2] > box[0]]
        if any(not re.match(r"\(?(?:FOUNDATION|CONC|CMU|MASONRY|WALL)", t.strip(), re.I) for t in under):
            continue
        for tip in tips(box, leaders):
            near = min(tags, key=lambda w: _gap(tip, w[:4]))
            if _gap(tip, near[:4]) <= NEAR_FT * ppf and not any(_gap(tip, r) <= 2 * NEAR_FT * ppf for r in given):
                out.append((text.strip(), box, near[4], near[:4]))
                break
    return out


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """existing_wall_new_footing findings, one per label. `every`: where the footing
    schedule is looked up (a review need not read it)."""
    import callouts
    import plan_match
    from footing_sizes import schedule_widths
    from pier_geometry import text_lines
    from rfi_checks import Finding, fingerprint, page_label
    from section_cuts import leader_lines
    from slab_openings import _evidence
    from tag_lengths import near_grid

    rows = {p.id: p for p in (every or pages) if p.discipline == "structural"}
    marks: dict[str, object] = {}
    said: dict[str, str] = {}
    for c in chunks:
        said[c.page_id] = said.get(c.page_id, "") + "\n" + c.text
        if c.page_id in rows and not c.ocr:
            for mark in schedule_widths(c.text):
                marks.setdefault(mark, rows[c.page_id])
    out, notes = [], []
    for row in pages:
        if not marks or row.discipline != "structural" or row.sheet_kind not in (None, "plan", "enlarged_plan", "other") \
                or not re.search(r"\bEXIST", said.get(row.id, ""), re.I):
            continue
        try:
            page = open_page(row.document_id, row.page_number)
            scales = plan_match.page_scales(page) if page is not None else None
            if not scales:
                continue
            ppf = min(scales)
            words = [tuple(w[:5]) for w in callouts.display_words(page)]
            hits = flagged([(t, tuple(r)) for t, r, _ in text_lines(page)], words, leader_lines(page), set(marks), ppf)
            if not hits:
                continue
            from slab_openings import _grid
            columns, lines = _grid(page)
            for text, box, mark, at in hits:
                where = near_grid(((at[0] + at[2]) / 2, (at[1] + at[3]) / 2), columns, lines) if columns and lines else None
                place = f" near grid {where}" if where else ""
                both = (min(box[0], at[0]), min(box[1], at[1]), max(box[2], at[2]), max(box[3], at[3]))
                sheet = page_label(row)
                out.append(Finding(
                    check_type=CHECK,
                    fingerprint=fingerprint(CHECK, row.document_id, str(row.page_number), mark, f"{round(at[0] / 20)}:{round(at[1] / 20)}"),
                    confidence="medium",
                    subject=f"Wall labeled existing with new footing mark {mark} on {sheet}{place}"[:120],
                    question=(f"{sheet} labels the wall{place} \"{text}\" and gives it footing mark {mark}, which is scheduled as a new "
                              f"wall footing on {page_label(marks[mark])}. Is the wall and its footing existing or new, and what are the "
                              f"top of wall and top of footing elevations?"),
                    evidence=[_evidence(row, page, both, ppf, f"{text} … {mark}", "finding")],
                    facts={"sheet": sheet, "mark": mark, "schedule": page_label(marks[mark]), "grid": str(where or "")},
                ))
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Existing walls on {page_label(row)}: could not read the drawing ({type(exc).__name__})")
    return out, notes
