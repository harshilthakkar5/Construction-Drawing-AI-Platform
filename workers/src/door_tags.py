"""Check: a door the door schedule lists that no floor plan tags.

Warner Park (Madison 9502) bidder question 41: A610's door schedule lists
opening 105D-4, A500's elevation shows it, and A101 tags 105D-1, 105D-2 ...
but not 105D-4: "Where is opening 105D-4 on A101?" A door with a schedule row
and no tag on any plan cannot be placed, and its hardware and frame cannot be
priced against a location.

Pure: pages and chunks in, findings out. Precision over recall:
  * a schedule page is one printing a DOOR / OPENING SCHEDULE heading, never
    "SEE DOOR SCHEDULE";
  * a door number is a room number plus a suffix (105D-4, 114B, D101A); a bare
    room number would match the room tag and never be missing;
  * the plans must tag doors as text: at least MIN_SHOWN scheduled doors are
    found on plans, and ANOTHER door of the same room is among them — so the
    plan that should carry this one is in the set and does tag its doors;
  * a plan page that also prints the schedule is not a plan here (its rows
    would read as tags);
  * OCR text may show a door (suppress) but never list one (raise).
"""

from __future__ import annotations

import re
from collections import defaultdict

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, fingerprint, normalize, page_label

CHECK = "door_not_on_plan"
# Scheduled doors the plans must tag before a missing one means anything.
MIN_SHOWN = 5
PLAN_KINDS = ("plan", "enlarged_plan")

_HEADING = re.compile(r"\b(?:DOOR|OPENING)S?\s+(?:(?:AND|&)\s+FRAME\s+)?SCHEDULE")
# 9361: SEE "DOOR SCHEDULE - PHASE 1 / PHASE 2" ON A6000-1 — a quote mark before the title.
_POINTER = re.compile(r"\b(?:SEE|REFER\s+TO|PER|IN)\s+(?:THE\s+)?[\"'\u201c\u2018(]?\s*$")
# 105D-4, 105-2 / 114B, D101A. Not a length (5'-0"), not part of a sheet or detail number.
DOOR = re.compile(r"""(?<![\w./'"-])(\d{3,4}[A-Z]?-\d{1,2}[A-Z]?|[A-Z]?\d{3,4}[A-Z]{1,2})(?![\w/'"-]|\.\d)""")
# "1200SF", "450LB": a quantity, not a door.
_UNITS = re.compile(r"\d(?:SF|LF|LB|CY|SY|GSF|NSF|PSF|PSI|KSI|MM|CM|IN|FT|HP|KW)$")
_ROOM = re.compile(r"[A-Z]?\d+")


def _schedule_page(upper: str) -> bool:
    return any(not _POINTER.search(upper[max(0, m.start() - 14):m.start()]) for m in _HEADING.finditer(upper))


def doors_not_on_plans(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    sheets = {normalize(p.sheet_number) for p in pages if p.sheet_number}
    schedule_pages = {c.page_id for c in chunks if _schedule_page(c.text.upper())}
    listed: dict[str, list[tuple[Page, Chunk, int, int]]] = defaultdict(list)
    shown: dict[str, tuple[Page, Chunk, int, int]] = {}
    elsewhere: dict[str, set[str]] = defaultdict(set)
    unsorted: set[str] = set()  # tagged on a sheet of no known kind, which may well draw a plan
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None:
            continue
        upper = chunk.text.upper()
        on_schedule = chunk.page_id in schedule_pages
        for m in DOOR.finditer(upper):
            door = m[1]
            if _UNITS.search(door) or normalize(door) in sheets:
                continue
            if on_schedule:
                if not chunk.ocr:
                    listed[door].append((page, chunk, m.start(), m.end()))
            elif page.sheet_kind in PLAN_KINDS:
                shown.setdefault(door, (page, chunk, m.start(), m.end()))
            else:
                elsewhere[door].add(page_label(page))
                if page.sheet_kind in (None, "other"):
                    unsorted.add(door)

    notes: list[str] = []
    on_plans = [d for d in listed if d in shown]
    if len(on_plans) < MIN_SHOWN:
        return [], notes
    rooms: dict[str, list[str]] = defaultdict(list)
    for door in on_plans:
        rooms[_ROOM.match(door)[0]].append(door)

    findings: list[Finding] = []
    for door in sorted(listed):
        siblings = sorted(rooms.get(_ROOM.match(door)[0], ()))
        # 8595 A404 ANCILLARY BUILDING: elevations and an enlarged plan that tags P100B and P100C.
        if door in shown or door in unsorted or not siblings:
            continue
        page, chunk, start, end = listed[door][0]
        schedule_sheet = page_label(page)
        sib = siblings[0]
        sib_page, sib_chunk, sib_start, sib_end = shown[sib]
        plan_sheet = page_label(sib_page)
        also = sorted(elsewhere[door])
        also_said = f" It appears on {', '.join(also[:3])}, but on no plan." if also else ""
        evidence = [
            _evidence(page, chunk, _quote(chunk.text, start, end), term=chunk.text[start:end]),
            _evidence(sib_page, sib_chunk, _quote(sib_chunk.text, sib_start, sib_end), role="context",
                      term=sib_chunk.text[sib_start:sib_end]),
        ]
        findings.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, normalize(door)),
            confidence="medium",
            subject=f"Door {door} is in the schedule on {schedule_sheet} but not tagged on any plan",
            question=(
                f"The door schedule on {schedule_sheet} lists door {door}, and {plan_sheet} tags "
                f"{', '.join(siblings[:4])} of the same room, but no floor plan tags {door}.{also_said} "
                f"Please show where door {door} is located on the plans, or remove it from the schedule."
            ),
            evidence=evidence,
            facts={"door": door, "schedule": schedule_sheet, "plan": plan_sheet, "siblings": siblings,
                   "elsewhere": also},
        ))
    return _cap(CHECK, findings, notes), notes
