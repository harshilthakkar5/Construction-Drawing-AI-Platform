"""Check: a footing detail printing a different width from the schedule mark the plan puts there — no model.

Warner Park (Madison 9502) bidder question 38: S200 tags the stoop footing W24
right beside the symbol for 2/S800, the wall footing schedule on S002 says W24
is 2'-4" wide, and 2/S800 (TYPICAL STOOP) prints "20\"x12\" FTG". Two drawings
give one footing two widths. The chain, every link measured:

  * the plan symbol pointing at a detail (callouts.py) has ONE footing tag
    right beside it (NEAR_PT) and no other within MARGIN_PT more;
  * the tag is a row of a WALL / CONTINUOUS footing schedule, read off the
    schedule's own text: the first length after the mark, under a WIDTH column;
  * the detail prints exactly one footing size ("20\"x12\" FTG", "2'-0\" WIDE
    FOOTING"), attributed to the detail by its title;
  * the two widths differ by at least MIN_DIFF_IN.
Any link missing, or two candidates for one, and nothing is said.
"""

from __future__ import annotations

import math
import re

import fitz

CHECK = "footing_size_conflict"
# shortcut: distances in points, not at the plan's printed scale; fine at 1/8"-1/4" plans, revisit for 1" plans.
NEAR_PT = 40.0
MARGIN_PT = 40.0
MIN_DIFF_IN = 2.0
PAD_PT = 18.0
# A wall footing wider than this is a misread row (an overall dimension), not a width.
MAX_WIDTH_IN = 240.0

_SCHEDULE = re.compile(r"\b(?:WALL|CONT(?:INUOUS)?\.?|STRIP)\s+FOOTINGS?\b(?:\s+\w+)?\s+(?:SCHEDULE|DIMENSIONS)")
_POINTER = re.compile(r"\b(?:SEE|REFER\s+TO|PER|REF)\s+(?:THE\s+)?$")
MARK = re.compile(r"^[A-Z]{1,3}-?\d{1,3}[A-Z]?$")
LENGTH = re.compile(r"""^(?:(\d{1,2})'\s*-?\s*(\d{1,2})(?:\s+\d/\d)?"|(\d{1,3})")$""")
_SIZE = r"""(\d{1,2}'\s*-\s*\d{1,2}"|\d{1,3}")"""
FOOTING_SIZE = re.compile(_SIZE + r"""\s*(?:WIDE\s*)?[xX×]\s*""" + _SIZE + r"""\s*(?:DEEP\s+)?(?:CONT(?:INUOUS)?\.?\s+)?(?:FTG|FOOTING)\b""")
FOOTING_WIDE = re.compile(_SIZE + r"""\s+WIDE\s+(?:CONT(?:INUOUS)?\.?\s+)?(?:FTG|FOOTING)\b""")


def inches(text: str) -> float | None:
    """2' - 4" → 28, 20" → 20; anything else None. Pure."""
    m = LENGTH.match(" ".join(text.split()))
    if not m:
        return None
    return float(m[3]) if m[3] else int(m[1]) * 12 + int(m[2])


def schedule_widths(text: str) -> dict[str, float]:
    """{mark: width in inches} from one chunk's text holding a wall / continuous
    footing schedule with a WIDTH column: each mark's first length below it. Pure."""
    upper = text.upper()
    if "WIDTH" not in upper or not any(not _POINTER.search(upper[max(0, m.start() - 8):m.start()])
                                       for m in _SCHEDULE.finditer(upper)):
        return {}
    lines = [" ".join(x.split()) for x in upper.splitlines()]
    out: dict[str, float] = {}
    for i, line in enumerate(lines[:-1]):
        if MARK.match(line):
            width = inches(lines[i + 1])
            if width is not None and 6 <= width <= MAX_WIDTH_IN:
                out.setdefault(line, width)
    return out if len(out) >= 2 else {}


def detail_widths(lines: list[tuple], titles: list[tuple]) -> dict[str, set[float]]:
    """{detail number: footing widths it prints}, from (text, display rect, vertical)
    lines and review_aids.detail_titles. Pure."""
    import review_aids

    out: dict[str, set[float]] = {}
    for text, rect, _ in lines:
        upper = " ".join(text.upper().split())
        for rx in (FOOTING_SIZE, FOOTING_WIDE):
            for m in rx.finditer(upper):
                width = inches(m[1])
                title = review_aids.title_of((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2, titles)
                if width is not None and title and title[0]:
                    out.setdefault(title[0], set()).add(width)
    return out


def tagged_callouts(words: list[tuple], marks: set[str]) -> list[tuple[dict, tuple]]:
    """(callout, the one scheduled tag right beside it) on a plan. Pure."""
    import callouts

    tags = [w for w in words if w[4] in marks]
    out = []
    for c in callouts.any_callouts(words):
        near = sorted((math.hypot((t[0] + t[2]) / 2 - c["x"], (t[1] + t[3]) / 2 - c["y"]), i)
                      for i, t in enumerate(tags))
        if not near or near[0][0] > NEAR_PT:
            continue
        if len(near) > 1 and near[1][0] < near[0][0] + MARGIN_PT and tags[near[1][1]][4] != tags[near[0][1]][4]:
            continue
        out.append((c, tags[near[0][1]]))
    return out


def _fmt(n: float) -> str:
    return f"{int(n // 12)}'-{int(n % 12)}\"" if n >= 12 else f"{int(n)}\""


def _box(row, rect) -> dict:
    return {"documentId": row.document_id, "pageNumber": row.page_number,
            "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
            "bbox": {"x": round(rect.x0 - PAD_PT, 2), "y": round(rect.y0 - PAD_PT, 2),
                     "width": round(rect.width + 2 * PAD_PT, 2), "height": round(rect.height + 2 * PAD_PT, 2)},
            "chunkId": None}


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """footing_size_conflict findings for the plans in `pages`, one per (detail, mark); `every` is where
    the schedule and the detail sheet are looked up (a review need not read them). (findings, notes)."""
    import callouts
    import review_aids
    from rfi_checks import Finding, _evidence, _quote, fingerprint, normalize, page_label

    every = every or pages
    by_page = {p.id: p for p in every}
    widths: dict[str, tuple[float, object, object]] = {}
    for chunk in chunks:
        if chunk.ocr or chunk.page_id not in by_page:
            continue
        for mark, width in schedule_widths(chunk.text).items():
            widths.setdefault(mark, (width, by_page[chunk.page_id], chunk))
    if not widths:
        return [], []
    sheets = {normalize(p.sheet_number): p for p in every if p.sheet_number}
    details: dict[str, dict[str, set[float]]] = {}
    out, seen = [], set()
    for row in pages:
        if row.sheet_kind not in (None, "plan", "enlarged_plan"):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None:
            continue
        for callout, tag in tagged_callouts(callouts.display_words(page), set(widths)):
            target = sheets.get(normalize(callout["sheet"]))
            if target is None:
                continue
            if target.id not in details:
                tpage = open_page(target.document_id, target.page_number)
                lines = review_aids._display_lines(tpage) if tpage is not None else []
                details[target.id] = detail_widths(lines, [t for t in review_aids.detail_titles(lines) if t[0]])
            printed = details[target.id].get(callout["detail"]) or set()
            mark = tag[4]
            width, sched_page, sched_chunk = widths[mark]
            if len(printed) != 1:
                continue
            drawn = next(iter(printed))
            key = (target.id, callout["detail"], mark)
            if abs(drawn - width) < MIN_DIFF_IN or key in seen:
                continue
            seen.add(key)
            ref = f"{callout['detail']}/{page_label(target)}"
            plan = page_label(row)
            schedule = page_label(sched_page)
            at = sched_chunk.text.upper().find(mark)
            evidence = [
                {**_box(row, fitz.Rect(callouts._stored(tag)) | fitz.Rect(callout["rect"])),
                 "quote": f"{mark} beside {ref}", "role": "finding"},
                {**_box(target, fitz.Rect(0, 0, 0, 0)), "bbox": None,
                 "quote": f"{ref}: footing {_fmt(drawn)} wide", "role": "finding"},
                _evidence(sched_page, sched_chunk, _quote(sched_chunk.text, max(at, 0), max(at, 0) + len(mark)),
                          role="context", term=mark),
            ]
            out.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, normalize(callout["sheet"]), callout["detail"], normalize(mark)),
                confidence="medium",
                subject=f"{mark} footing at {ref}: {_fmt(width)} in the schedule, {_fmt(drawn)} in the detail"[:120],
                question=(f"{plan} tags the footing at detail {ref} as {mark}, which the footing schedule on {schedule} "
                          f"gives as {_fmt(width)} wide, but detail {ref} shows the footing {_fmt(drawn)} wide. "
                          f"Which width governs at this location?"),
                evidence=evidence,
                facts={"mark": mark, "detail": ref, "schedule": schedule, "plan": plan,
                       "scheduleWidth": width, "detailWidth": drawn},
            ))
    return out, []
