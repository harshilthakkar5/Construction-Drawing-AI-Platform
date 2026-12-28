"""A trench drain the plumbing plan puts in the slab that neither the structural
nor the architectural plan draws. Read off the drawings, no model.

Madison 9782 Ops bidder question (Add. 5 Q11): P101B1, P101B2 and P101C draw
trench drains TD-1 down both drive aisles of the vehicle garage; S101B and A101B
draw the same drains in the wash bays beside it and nothing in the garage, so the
slab there has no trench, no thickening and no slopes to it.

A drain counts only when its tag (TD-1, 4"TD-1, TRENCH DRAIN) sits beside two
parallel lines a trench apart and at least MIN_FT long: a tile shower's channel
drain is shorter. An existing one, "(E)", is not new work. The plan it is looked for on
must be of the same floor and line up by grid names, and is only judged where its
own grid covers the drain. Any plan drawing it, or structure's plan naming trench
drains itself, answers.
"""

from __future__ import annotations

import collections
import re
import statistics

CHECK = "trench_drain_missing"
TAG = re.compile(r"(?:\d{1,2}(?:\s\d/\d)?\"\s*)?(TD(?:-?\d+[A-Z]?)?|TRENCH DRAIN)$", re.I)
_TRENCH = re.compile(r"\bTRENCH\s+DRAINS?\b", re.I)
_HINT = re.compile(r"TD-?\d|\bTD\b|TRENCH DRAIN", re.I)
_EXISTING = re.compile(r"\(E\)|\bEX(?:IST(?:ING)?)?\b", re.I)
# A plan of the slab on grade, by the words on it: reading a sheet's grid takes seconds.
_ON_GRADE = re.compile(r"\b(?:FOUNDATION|SLAB|FLATWORK)[ \w-]{0,20}\bPLAN\b|\bPARTIAL\s+FOUNDATION\b"
                       r"|^(?!.*\b(?:SEE|REFER|PER)\b).{0,20}\b(?:FIRST|1ST|GROUND)\s+FLOOR\b[ \w-]{0,20}\b(?:PLAN|AREA|ZONE)\b",
                       re.I | re.M)
# "TD-2 | TRENCH DRAIN | ZURN | 30\" LONG … LINEAR SHOWER DRAIN" (7528's fixture schedule).
_SHOWER = r"\b(?:(?!\bTD-?\d)[\s\S]){0,160}\bSHOWER"
MIN_FT = 8.0                    # a channel drain in a shower or at a door is shorter
MIN_GAP_IN, MAX_GAP_IN = 3.0, 24.0
TAG_FT = 6.0                    # a tag sits this close to its drain
NEAR_FT = 2.0                   # the other plan draws it within this of the same place
COVER = 0.5                     # and along at least this share of it
MAX_EVIDENCE = 6


def long_lines(segs, ppf: float, least: float) -> list[tuple[str, float, float, float]]:
    """("h" | "v", offset, from, to) for the axis-aligned lines at least `least` ft
    long, pieces of one line joined. `segs`: (x0, y0, x1, y1, …) display. Pure."""
    rows = collections.defaultdict(list)
    for x0, y0, x1, y1, *_ in segs:
        if abs(y1 - y0) <= 0.3 < abs(x1 - x0):
            rows["h", round((y0 + y1), 0) / 2].append((min(x0, x1), max(x0, x1)))
        elif abs(x1 - x0) <= 0.3 < abs(y1 - y0):
            rows["v", round((x0 + x1), 0) / 2].append((min(y0, y1), max(y0, y1)))
    out = []
    for (way, at), spans in rows.items():
        spans.sort()
        lo, hi = spans[0]
        for a, b in spans[1:] + [(float("inf"), 0)]:
            if a - hi <= 0.5:
                hi = max(hi, b)
                continue
            if hi - lo >= least * ppf:
                out.append((way, at, lo, hi))
            lo, hi = a, b
    return out


def channels(lines, ppf: float, least: float = MIN_FT) -> list[tuple[str, float, float, float]]:
    """Two parallel lines a trench's width apart: ("h" | "v", centre, from, to). Pure."""
    out = []
    by_way = collections.defaultdict(list)
    for way, at, lo, hi in lines:
        by_way[way].append((at, lo, hi))
    for way, rows in by_way.items():
        rows.sort()
        for i, (a, lo, hi) in enumerate(rows):
            for b, lo2, hi2 in rows[i + 1:]:
                if (b - a) / ppf * 12 > MAX_GAP_IN:
                    break
                l, h = max(lo, lo2), min(hi, hi2)
                if (b - a) / ppf * 12 >= MIN_GAP_IN and h - l >= least * ppf:
                    out.append((way, (a + b) / 2, l, h))
    return out


def drains(tags, lines, ppf: float) -> list[tuple[str, tuple]]:
    """(tag, channel) for every tag beside a channel drawn end to end: the pair's
    two lines start and stop together. `tags`: (text, x, y). Pure."""
    found = {}
    ends = 1.0 * ppf
    capped = [c for c in channels(lines, ppf)
              if sum(1 for w, at, lo, hi in lines if w == c[0] and abs(at - c[1]) <= MAX_GAP_IN / 12 * ppf
                     and abs(lo - c[2]) <= ends and abs(hi - c[3]) <= ends) >= 2]
    for text, x, y in tags:
        beside = [(abs((y if c[0] == "h" else x) - c[1]), c) for c in capped
                  if c[2] <= (x if c[0] == "h" else y) <= c[3]]
        if beside and min(beside)[0] <= TAG_FT * ppf:
            found.setdefault(min(beside)[1], text)
    return [(t, c) for c, t in found.items()]


def place(at, here, there, ratio: float):
    """A point of one plan on another by same-named grid lines, or None. One way may
    share a single line when the other shares three that agree: the sheets are then
    known to be drawn alike. `here`, `there`: ({label: x}, {label: y}). Pure."""
    votes = [[b[k] + (v - a[k]) * ratio for k in a if k in b] for v, a, b in zip(at, here, there)]
    if not all(votes) or max(map(len, votes)) < 2 or min(map(len, votes)) == 1 and max(map(len, votes)) < 3:
        return None
    out = []
    for to in votes:
        m = statistics.median(to)
        if len(to) > 1 and sum(abs(t - m) <= 6 for t in to) < max(2, 0.8 * len(to)):
            return None
        out.append(m)
    return out[0], out[1]


def drawn_at(channel, others, ppf: float) -> bool:
    """One of the plan's own channels runs along this one. Pure."""
    way, at, lo, hi = channel
    covered = [(max(lo, a), min(hi, b)) for w, c, a, b in others if w == way and abs(c - at) <= NEAR_FT * ppf]
    return sum(b - a for a, b in covered if b > a) >= COVER * (hi - lo)


def _read(page) -> dict | None:
    import page_memo
    import plan_match
    from slab_openings import _grid, _segs

    def compute():
        scales = plan_match.page_scales(page)
        if not scales:
            return {}
        ppf = min(scales)
        return {"ppf": ppf, "grid": list(_grid(page)), "lines": long_lines(_segs(page), ppf, 1.0)}

    return page_memo.memo("trench_drains@1", page, compute) or None


def _tags(page) -> list[tuple[str, float, float]]:
    from pier_geometry import text_lines

    out = []
    for text, r, _ in text_lines(page):
        m = TAG.fullmatch(text.strip())
        if m and not _EXISTING.search(text):
            out.append((m.group(1).upper(), (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))
    return out


def _ends(c) -> tuple[tuple[float, float], tuple[float, float]]:
    way, at, lo, hi = c
    return ((lo, at), (hi, at)) if way == "h" else ((at, lo), (at, hi))


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """trench_drain_missing findings, one per tag. `every`: the project's pages: the
    plumbing plans and the plans that may answer need not all be reviewed."""
    from rfi_checks import Finding, fingerprint, page_label
    from slab_openings import _evidence, floor_of
    from tag_lengths import near_grid

    said = collections.defaultdict(str)
    for c in chunks:
        said[c.page_id] += "\n" + c.text
    rows = every or pages
    reviewed = {p.id for p in pages}
    plan = lambda r: r.sheet_kind in (None, "plan", "enlarged_plan", "other")
    slabs = [r for r in rows if r.discipline in ("structural", "architectural") and plan(r)
             and floor_of(r.region_text) in (None, "LEVEL 1") and _ON_GRADE.search(said[r.id])]
    notes: list[str] = []
    seen_plans: dict[str, tuple | None] = {}

    def slab(s):
        """(page, what it draws, its channels), read once a run."""
        if s.id not in seen_plans:
            other = open_page(s.document_id, s.page_number)
            there = _read(other) if other is not None else None
            usable = there and all(there["grid"])
            seen_plans[s.id] = (other, there, channels(there["lines"], there["ppf"], 2.0)) if usable else None
        return seen_plans[s.id]

    found: dict[str, list] = {}
    shower = lambda tag: any(re.search(re.escape(tag) + _SHOWER, said[r.id], re.I) for r in rows if r.discipline == "plumbing")
    for p in rows:
        if p.discipline != "plumbing" or not plan(p) or not _HINT.search(said[p.id]):
            continue
        try:
            page = open_page(p.document_id, p.page_number)
            tags = _tags(page) if page is not None else []
            here = _read(page) if tags else None
            for tag, c in drains(tags, here["lines"], here["ppf"]) if here else []:
                looked = {}
                for s in slabs:
                    got = slab(s)
                    if not got:
                        continue
                    other, there, drawn = got
                    ratio = there["ppf"] / here["ppf"]
                    ends = [place(e, here["grid"], there["grid"], ratio) for e in _ends(c)]
                    if None in ends:
                        continue
                    (x0, y0), (x1, y1) = ends
                    gx, gy = there["grid"]
                    # Past this plan's last READ grid line it may still draw the drain (7528 S-111A, line 16).
                    if drawn_at(("h", y0, x0, x1) if c[0] == "h" else ("v", x0, y0, y1), drawn, there["ppf"]):
                        looked = None
                        break
                    # The part of the drain this plan covers.
                    x0, x1 = max(x0, min(gx.values())), min(x1, max(gx.values()))
                    y0, y1 = max(y0, min(gy.values())), min(y1, max(gy.values()))
                    on = ("h", y0, x0, x1) if c[0] == "h" else ("v", x0, y0, y1)
                    if x1 < x0 or y1 < y0 or on[3] - on[2] < MIN_FT * there["ppf"]:
                        continue
                    if drawn_at(on, drawn, there["ppf"]) or \
                            s.discipline == "structural" and _TRENCH.search(said[s.id]):
                        looked = None
                        break
                    looked.setdefault(s.discipline, (s, other, there["ppf"], on))
                if looked and "structural" in looked:
                    found.setdefault(tag, []).append((p, page, here, c, looked))
        except Exception as exc:  # one unreadable drawing is a note, never a failed scan
            notes.append(f"Trench drains on {page_label(p)}: could not read the drawing ({type(exc).__name__})")
    out = []
    for tag, hits in sorted(found.items()):
        if shower(tag) or not any(r.id in reviewed for p, _, _, _, looked in hits for r in [p] + [v[0] for v in looked.values()]):
            continue
        evidence, seen = [], set()
        for p, page, here, c, looked in hits:
            shown = [(p, page, here["ppf"], c, f"trench drain {tag}", "context")]
            shown += [(s, other, ppf, on, "no trench drain drawn here", "finding") for s, other, ppf, on in looked.values()]
            for row, pg, ppf, (way, at, lo, hi), quote, role in shown:
                if row.id not in seen and len(evidence) < MAX_EVIDENCE:
                    seen.add(row.id)
                    (x0, y0), (x1, y1) = _ends((way, at, lo, hi))
                    evidence.append(_evidence(row, pg, (x0, y0, x1, y1), ppf, quote, role))
        names = lambda d: ", ".join(dict.fromkeys(page_label(h[4][d][0]) for h in hits if d in h[4]))
        plumbing = ", ".join(dict.fromkeys(page_label(h[0]) for h in hits))
        others = " and ".join(n for n in (names("structural"), names("architectural")) if n)
        p, page, here, c, _ = hits[0]
        (x0, y0), (x1, y1) = _ends(c)
        at = near_grid(((x0 + x1) / 2, (y0 + y1) / 2), *here["grid"])
        named = tag if tag != "TRENCH DRAIN" else "trench"
        out.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, tag, others),
            confidence="medium",
            subject=f"Trench drains {'' if named == 'trench' else named + ' '}on plumbing plans only"[:120],
            question=(f"{plumbing} draw{'s' if ',' not in plumbing else ''} {len(hits)} run{'s' if len(hits) != 1 else ''} of "
                      f"trench drain{'' if named == 'trench' else ' ' + named} in the slab, the first near grid {at}. {others} "
                      f"draw{'s' if ',' not in others and ' and ' not in others else ''} no trench there. Are the drains required, "
                      f"and what are the slab depth, thickening and slopes at them?"),
            evidence=evidence,
            facts={"tag": tag, "plumbing": plumbing, "plans": others, "grid": str(at)},
        ))
    return out, notes
