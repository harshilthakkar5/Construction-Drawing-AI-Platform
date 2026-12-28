"""A concrete floor finish the finish plan gives a room and the room finish
schedule does not. Read off word positions and drawn walls, no model.

Madison 9782 Ops bidder questions (Add. 2 Q21-Q24): AI101 marks CONC-2 at the door
into room 153 and AI601's schedule lists CONC-3, a different coating; 159, 161 and
136 are the same.

A finish code on the plan belongs to a room when the line between the code and the
room's number crosses no wall. At a floor transition two codes stand either side of
one symbol, so each speaks only for its own side. It is a conflict only when NO
room that code can see is scheduled with it. A room number printed outside its own
door (a toilet's, in the corridor) is left alone: the code across the symbol is then
the one it is scheduled with, and nothing else is on that side. Concrete finishes
only: a carpet or tile difference is another trade's.
"""

from __future__ import annotations

import collections
import math
import re

CHECK = "floor_finish_conflict"
CODE = re.compile(r"[A-Z]{1,5}-\d{1,2}[A-Z]?")
ROOM = re.compile(r"[A-Z]?\d{2,4}[A-Z]?")
_CONCRETE = re.compile(r"\bCONCRETE\b", re.I)
PAIR_PT = 80.0        # the two codes of one transition symbol
SEE_FT = 40.0         # a code speaks for a room whose number is this close
WALL_FT = 2.5         # a drawn line at least this long may be a wall
CLEAR = 1.25          # another room's number must be this much further away
MAX_EVIDENCE = 6


def rows_of(words) -> dict[str, tuple[set[str], tuple]]:
    """{room: (its floor codes, the row's floor cell box)} of a room finish schedule:
    the header line reads NUMBER / NO. … FLOOR BASE. `words`: (x0, y0, x1, y1, text)
    display. Pure."""
    out: dict[str, tuple] = {}
    for w in words:
        if w[4].upper() != "FLOOR":
            continue
        h, mid = w[3] - w[1], (w[1] + w[3]) / 2
        line = [o for o in words if abs((o[1] + o[3]) / 2 - mid) <= h / 2]
        base = [o for o in line if o[4].upper() == "BASE" and 0 < o[0] - w[2] <= 30 * h]
        number = [o for o in line if o[4].upper() in ("NUMBER", "NO.", "NO", "#") and 0 < w[0] - o[2] <= 60 * h]
        if not base or not number:
            continue
        base, number = min(base), max(number)
        for o in words:
            if o[1] <= w[3] or not ROOM.fullmatch(o[4]) or not number[0] - 3 * h <= (o[0] + o[2]) / 2 <= number[2] + 3 * h:
                continue
            y = (o[1] + o[3]) / 2
            cell = [q for q in words if abs((q[1] + q[3]) / 2 - y) <= h / 2 and w[0] - 4 * h <= q[0] < base[0] - h / 2]
            codes = {c for q in cell for c in CODE.findall(q[4].upper())}
            if codes:
                out[o[4]] = (codes, (o[0], o[1], max(q[2] for q in cell), o[3]))
    return out


def crosses(a, b, walls) -> bool:
    """The segment a-b crosses one of `walls` ((x0, y0, x1, y1)). Pure."""
    (px, py), (qx, qy) = a, b
    for x0, y0, x1, y1 in walls:
        if max(x0, x1) < min(px, qx) or min(x0, x1) > max(px, qx) or max(y0, y1) < min(py, qy) or min(y0, y1) > max(py, qy):
            continue
        d1 = (qx - px) * (y0 - py) - (qy - py) * (x0 - px)
        d2 = (qx - px) * (y1 - py) - (qy - py) * (x1 - px)
        d3 = (x1 - x0) * (py - y0) - (y1 - y0) * (px - x0)
        d4 = (x1 - x0) * (qy - y0) - (y1 - y0) * (qx - x0)
        if d1 * d2 < 0 and d3 * d4 < 0:
            return True
    return False


def disagreements(codes, rooms, walls, listed, ppf: float) -> list[tuple[str, str, tuple]]:
    """(room, the plan's code, where) for each code no room it can see is scheduled
    with. `codes`, `rooms`: (text, x, y); `listed`: {room: floor codes}. Pure."""

    def seen(x, y, from_x, from_y):
        """The rooms on the side of (x, y) away from the other code, nearest first; None
        when the nearest is behind a wall or shares the place with one that is."""
        near = sorted((math.dist((x, y), (u, v)), r, u, v) for r, u, v in rooms
                      if (x - from_x) * (u - x) + (y - from_y) * (v - y) > 0)
        near = [n for n in near if n[0] <= SEE_FT * ppf]
        clear = [n for n in near if not crosses((x, y), n[2:], walls)]
        if not clear or clear[0] != near[0] or len(near) > 1 and near[1][0] < CLEAR * near[0][0] and near[1] not in clear:
            return None
        return [r for _, r, _, _ in clear]

    out = {}
    for text, x, y in codes:
        # Both codes of a transition: SC-1 alone is a shower curtain on one Navy sheet, sealed concrete on the next.
        partner = min(((math.dist((x, y), (u, v)), t, u, v) for t, u, v in codes if t != text), default=None)
        if not partner or partner[0] > PAIR_PT:
            continue
        _, other, u, v = partner
        mine = seen(x, y, u, v)
        if not mine or any(text in listed.get(r, {text}) for r in mine):
            continue
        across = seen(u, v, x, y)
        if other in listed[mine[0]] and not (across and all(other not in listed.get(r, {other}) for r in across)):
            continue
        out.setdefault((mine[0], text), (x, y))
    return [(room, text, at) for (room, text), at in sorted(out.items())]


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """floor_finish_conflict findings, one per plan and schedule, listing the rooms.
    `every`: where the schedule is looked up (a review need not read it)."""
    import plan_match
    from rfi_checks import Finding, fingerprint, page_label
    from slab_openings import _evidence, _segs

    said: dict[str, str] = collections.defaultdict(str)
    for c in chunks:
        if not c.ocr:
            said[c.page_id] += "\n" + c.text
    rows = [p for p in (every or pages) if p.discipline in ("architectural", "interiors")]
    reviewed = {p.id for p in pages}
    notes: list[str] = []

    def words_of(page):
        m = page.rotation_matrix
        import fitz
        return [(*(fitz.Rect(w[:4]) * m), w[4]) for w in page.get_text("words")]

    schedules = []
    for p in rows:
        text = said[p.id].upper()
        if not (re.search(r"\bFLOOR\b", text) and re.search(r"\bBASE\b", text) and re.search(r"\b(?:ROOM|NAME)\b", text)
                and len(CODE.findall(text)) >= 10):
            continue
        try:
            page = open_page(p.document_id, p.page_number)
            listed = rows_of(words_of(page)) if page is not None else {}
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Room finishes on {page_label(p)}: could not read the drawing ({type(exc).__name__})")
            continue
        if len(listed) >= 3:
            schedules.append((p, page, listed))
    # A room number two schedules list (one per building) names two rooms.
    count = collections.Counter(r for _, _, listed in schedules for r in listed)
    out = []
    for s, sheet, listed in schedules:
        family = {c for codes, _ in listed.values() for c in codes}
        concrete = {c for c in family if c.startswith("CONC") or any(_CONCRETE.search(t[m.end():m.end() + 60]) for t in [said[s.id]]
                                             for m in re.finditer(rf"\b{re.escape(c)}\b", t))}
        floors = {r: codes for r, (codes, _) in listed.items() if count[r] == 1}
        for p in rows if concrete else []:
            if p.id == s.id and not re.search(r"\bPLAN\b", said[p.id]) or not {p.id, s.id} & reviewed \
                    or sum(1 for c in CODE.findall(said[p.id]) if c in family) < 2:
                continue
            try:
                page = open_page(p.document_id, p.page_number)
                scales = plan_match.page_scales(page) if page is not None else None
                if not scales:
                    continue
                ppf, words = min(scales), words_of(page)
                mid = lambda w: (w[4], (w[0] + w[2]) / 2, (w[1] + w[3]) / 2)
                codes = [mid(w) for w in words if w[4] in family]
                rooms = [mid(w) for w in words if w[4] in floors]
                walls = [g[:4] for g in _segs(page) if not g[4] and math.dist(g[:2], g[2:4]) >= WALL_FT * ppf]
                bad = [(r, c, at) for r, c, at in disagreements(codes, rooms, walls, floors, ppf) if {c, *floors[r]} & concrete]
            except Exception as exc:
                notes.append(f"Room finishes on {page_label(p)}: could not read the drawing ({type(exc).__name__})")
                continue
            if not bad:
                continue
            each = "; ".join(f"room {r}: {c} on the plan, {'/'.join(sorted(floors[r]))} in the schedule" for r, c, _ in bad[:8])
            evidence = []
            for r, c, (x, y) in bad[:MAX_EVIDENCE // 2]:
                evidence.append(_evidence(p, page, (x - 15, y - 15, x + 15, y + 15), ppf, f"{c} at room {r}", "finding"))
                evidence.append(_evidence(s, sheet, listed[r][1], 1.0, f"{r} … {'/'.join(sorted(floors[r]))}", "finding"))
            out.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, page_label(p), page_label(s), *sorted(r for r, _, _ in bad)),
                confidence="medium",
                subject=f"Concrete floor finish differs between {page_label(p)} and {page_label(s)}"[:120],
                question=(f"{page_label(p)} and the room finish schedule on {page_label(s)} give different floor finishes: {each}. "
                          f"Which finish applies in each room?"),
                evidence=evidence,
                facts={"plan": page_label(p), "schedule": page_label(s), "rooms": ", ".join(r for r, _, _ in bad)},
            ))
    return out, notes
