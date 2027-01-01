"""Deterministic checks that find RFI-worthy gaps in a drawing set.

This module DECIDES what is missing. `rfi_scan.py` hands each finding to a
model to be worded as a question, and that is all the model does. The split
is the design, not a convenience:

    A model asked "what is missing from these drawings?" writes a fluent,
    confident list, and nothing tells the real items from the invented ones.
    An RFI that is not real costs an engineer an afternoon and costs the tool
    its credibility, so every finding here comes from the project's own data
    and carries the evidence a person needs to check it in one click.

Four checks, each precise before it is thorough — a missed gap is found the
normal way, a false one is a question someone has to answer:

  dangling_reference   a sheet the drawings point at ("SEE 5/S-501") that the
                       set's own sheet index does not list (one merely not
                       uploaded is a note, not an RFI).
  unscheduled_mark     a mark on a plan (PC4) whose family has a schedule in
                       the set (PC1, PC2, PC3) with no row for it.
  open_item_note       text the drafter left open for the DESIGNER: TBD, TO BE
                       DETERMINED, ???. Not "verify in field" or "by
                       contractor", which are someone else's work.
  grid_mismatch        one grid line named differently by two drawings
                       (rfi_grid.py — read from the PDF's geometry, the one
                       check that is not built on text).
  tag_value_conflict   one equipment tag printed with two different ratings
                       on two sheets: RTU-3 at 80 MBH on the gas riser and the
                       mezzanine piping plan, 100 MBH on the roof piping plan.
  undefined_tag        a tag (TA-01) drawn while its siblings are named on the
                       drawings ("GRAB BARS, TA-02") and it is not (undefined_tags.py).
  door_not_on_plan     a door the door schedule lists that no floor plan tags, while
                       the plans tag the room's other doors (door_tags.py).
  deferral_loop        two disciplines' notes each sending the reader to the other
                       for one value ("SEE ARCH FOR LEDGE ELEVATIONS" / "CONCRETE
                       LEDGE - SEE STRUCTURAL FOR ELEVATIONS", deferral_loops.py).
  illegible_schedule   a schedule pasted onto a sheet as a picture too coarse
                       to read (page_ocr.py measured it): its values cannot
                       be checked by anyone, so the question is a legible copy.

Text read by OCR (words drawn as shapes, page_ocr.py) is checked like the text
layer, but a finding that rests on it is capped at MEDIUM and says so: OCR
misreads, and a misread mark is a false finding.

Everything here is pure — pages and chunks in, findings out — so every rule
and every guard is tested without a database or a PDF. Only `kind="text"`
chunks are ever passed in: a description is a vision model's account of the
drawing, and a finding built on one would be a model's claim wearing a
check's confidence.
"""

from __future__ import annotations

import hashlib
import doc_errors
import re
from collections import Counter
from dataclasses import dataclass, field

from classify import PREFIX_TO_DISCIPLINE, prefix_discipline

# Keys written into rfi_candidates.checkType. Mirrored as RFI_CHECK_LABELS in
# @cdip/shared, and test_rfi_checks reads that file to fail on a drift — a
# check the UI has no label for renders as its raw key.
CHECK_TYPES = ("dangling_reference", "unscheduled_mark", "open_item_note", "grid_mismatch", "tag_value_conflict",
               "illegible_schedule", "missing_plan_level",
               # read off the PDF by rfi_scan (element_marks.py, column_schedule.py):
               "unmarked_element", "unsized_column", "twin_column_cap", "untagged_pile_cap",
               # detail_map.py: a symbol pointing at a detail its sheet does not have
               "missing_detail",
               # schedule_loops.py: a schedule row and a plan pointing at each other
               "schedule_plan_loop",
               # tag_lengths.py: one copy of a tag printed without the length the others carry
               "tag_missing_length",
               # undefined_tags.py: a tag drawn with no label, legend or schedule naming it
               "undefined_tag",
               # door_tags.py: a scheduled door (105D-4) no floor plan tags
               "door_not_on_plan",
               # a mark schedule (BP1-BP5) none of whose marks any other drawing prints
               "schedule_not_used",
               # deferral_loops.py: two disciplines' notes sending the reader to each other for one value
               "deferral_loop",
               # pit_depths.py: one sump / elevator pit given two depths by two disciplines
               "pit_depth_conflict",
               # stairs.py: concrete steps no sheet details, or a flight whose risers do not add up
               "stair_gap",
               # no_detail.py: bollards, equipment pads, pole bases ... called for and sized on no sheet
               "concrete_item_no_detail",
               # datums.py: the project's own zero tied to two civil elevations
               "datum_conflict",
               # sog_thickness.py: a slab-on-grade thickness architectural prints and structural never does
               "slab_thickness_conflict",
               # two_values.py: one concrete element's strength, pad or insulation given two values
               "element_value_conflict",
               # level_elevations.py: one named floor level marked at two heights
               "level_elevation_conflict",
               # footing_tops.py: a footing top printed as high as the slab
               "footing_top_at_slab",
               # mark_notes.py: a plan note at a mark, another length in that mark's schedule entry
               "mark_note_conflict",
               # pier_geometry.py: a pier a little off its grid line, a pier top above its grade beam
               "pier_off_grid", "pier_above_grade_beam",
               # pilaster_width.py: a pilaster drawn a different width from its detail
               "pilaster_width",
               # detail_location.py: a detail titled at a grid the plan pointing at it does not have
               "detail_location",
               # deferred_at_grid.py: a view drawn for grid crossings says SEE PLAN; the plan prints nothing there
               "deferred_at_grid",
               # footing_sizes.py: the plan's footing mark at a detail, a different width in that detail
               "footing_size_conflict",
               # section_cuts.py: a foundation wall with no section cut, on a plan that cuts most of its walls
               "wall_without_section",
               # wall_materials.py: a CMU-wall section and a concrete-wall section cut through walls drawn alike
               "wall_material_conflict",
               # slab_openings.py: an opening the architect dimensions, not on the structural plan or another size
               "slab_opening_conflict",
               # wall_layout.py: a wall with a doorway on the structural plan, blank on the architect's
               "wall_layout_conflict",
               # wall_places.py: one wall dimensioned from the same grid line at two distances
               "wall_place_conflict",
               # section_thickness.py: a wall drawn one thickness, its section dimensioned another
               "wall_thickness_conflict",
               # footing_piles.py: a column footing with a load and no pile, on a plan that puts piles in the others
               "footing_without_piles",
               # footing_removal.py: the demolition plan removes less slab than the new footing needs
               "footing_removal_narrow",
               # slab_recess.py: a recessed slab the architect labels where the foundation plan prints nothing about the slab's level
               "slab_recess_not_structural",
               # schedule_blanks.py: one schedule row leaves blank a column every other row fills
               "schedule_blank_cell",
               # toppings.py: a concrete topping the architect hands to structural with another thickness or material than structural prints
               "topping_conflict",
               # trench_drains.py: a trench drain the plumbing plan draws that no structural or architectural plan does
               "trench_drain_missing",
               # existing_walls.py: a wall labelled EXISTING that carries a new wall footing's mark
               "existing_wall_new_footing",
               # floor_finishes.py: a concrete floor finish that differs between the finish plan and the room finish schedule
               "floor_finish_conflict",
               # parapets.py: CMU parapets the architect details on metal deck, on no structural drawing
               "parapet_not_structural",
               # section_extents.py: two sections of one name cut far apart through one wall
               "section_extent_unclear",
               # wall_tops.py: a site wall whose detail leaves its top to a grading plan that gives fewer tops than walls
               "wall_top_missing",
               # wide_openings.py: brick over glazing wider than any scheduled lintel
               "opening_wider_than_lintels",
               # roof_plans.py: roof deck called out in a set with no roof plan
               "roof_plan_missing",
               # missing_schedules.py: a structural detail sending a size to a schedule the set does not have
               "schedule_missing",
               # base_plates.py: a column on a foundation plan whose size the base plate schedule leaves out
               "base_plate_missing",
               # existing_joints.py: new footings matched to an existing foundation, with nothing joining them
               "existing_foundation_joint",
               # pits.py: a pit whose design is left to the contractor and drawn, or with nothing under its slab
               "design_delegated_drawn", "pit_base_missing",
               # expansion_joints.py: a joint detailed in the walls that no drawing carries into the floor
               "expansion_joint_no_floor",
               # empty_tags.py: a tag symbol on a plan with nothing in it
               "empty_tag",
               # geometry_checks.py, on the sheet pairs the scan lines up:
               "grid_spacing", "column_mismatch")
# The two above that compare a PAIR of sheets the scan lined up
# (geometry_checks.py) rather than the text run_all reads.
PAIR_CHECK_TYPES = ("grid_spacing", "column_mismatch")
# Read off one sheet's PDF by rfi_scan (element_marks.py), not by run_all.
PDF_CHECK_TYPES = ("unmarked_element", "unsized_column", "twin_column_cap", "untagged_pile_cap", "missing_detail",
                   "schedule_plan_loop", "tag_missing_length", "pier_off_grid", "pier_above_grade_beam",
                   "pilaster_width", "detail_location", "deferred_at_grid", "footing_size_conflict",
                   "wall_without_section", "wall_material_conflict",
                   "slab_opening_conflict", "wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict",
                   "footing_without_piles",
                   "footing_removal_narrow",
                   "slab_recess_not_structural",
                   "schedule_blank_cell",
                   "topping_conflict",
                   "trench_drain_missing", "existing_wall_new_footing", "floor_finish_conflict",
                   "parapet_not_structural", "section_extent_unclear", "wall_top_missing", "opening_wider_than_lintels",
                   "empty_tag")
# Written only by the targeted review. Empty since the scan lines up sheet
# pairs itself (column_mismatch used to need a review's two named sheets).
REVIEW_CHECK_TYPES: tuple[str, ...] = ()

# Evidence kept per finding. A TBD repeated in the general notes of forty
# sheets is ONE open item; forty evidence rows would bury the one that matters.
MAX_EVIDENCE = 5
# A scan that proposes three hundred RFIs has stopped being reviewable. The cap
# is per check so one noisy check cannot crowd the others out, and hitting it
# is reported in the scan's notes rather than silently truncating.
MAX_FINDINGS_PER_CHECK = 100
# A schedule needs at least this many marks of a family before a mark missing
# from it means anything: one row is as likely a note as a schedule.
MIN_SCHEDULE_MARKS = 2
_MARK_COLUMN = re.compile(r"(?m)^\s*(?:[A-Z]+ ){0,3}MARK\s*$")  # "MARK", or "RETAINING WALL MARK" (9361 S3002-1)
# Below this many sheet numbers read, the set's numbering FORMAT is unknown and
# every reference would look dangling.
MIN_KNOWN_SHEETS = 2
# Sheets a two-letter prefix needs before it counts as one of the set's own.
MIN_OWN_PREFIX = 3


@dataclass(frozen=True)
class Page:
    id: str
    document_id: str
    page_number: int
    combined_page_number: int | None
    sheet_number: str | None
    # The title-block text the region scrape read. A sheet whose number the
    # classifier failed to extract still usually has it in here, which is the
    # last guard before calling a reference to it dangling.
    region_text: str | None = None
    # pages.discipline, from the sheet number. The grid check compares grids
    # ACROSS disciplines; None (no sheet number read) compares with anything.
    discipline: str | None = None
    # page_ocr.py's pictures on this page that are too coarse to read:
    # ({"b": [x0, y0, x1, y1] unrotated, "dpi": ..., "lines": ..., "readable": ...}, ...)
    illegible_pictures: tuple = ()
    # sheet_facts' kind (plan, section, elevation …), or None before a scan
    # read it. Grids are compared across sheets only between PLANS.
    sheet_kind: str | None = None


@dataclass(frozen=True)
class Chunk:
    id: str
    page_id: str
    text: str
    bbox: dict | None
    # Normalized identifiers from chunk_identifiers — the ONE definition of
    # what an identifier is (cdip_identifiers() in SQL). Not re-derived here.
    identifiers: tuple[str, ...] = ()
    # True when the text was READ by OCR off words drawn as shapes rather than
    # lifted from the text layer (chunks.sourceModel "ocr:…").
    ocr: bool = False


@dataclass
class Finding:
    check_type: str
    fingerprint: str
    confidence: str  # high | medium | low
    subject: str
    question: str
    evidence: list[dict]
    # Structured facts the model may use when it words the question. The
    # wording guard in rfi_scan.py rejects a reply that names an identifier
    # found in neither these facts nor the evidence quotes.
    facts: dict = field(default_factory=dict)


# --- Normalization -----------------------------------------------------------


def normalize(token: str) -> str:
    """Upper-case with every non-alphanumeric removed: "S-501" -> "S501".

    The same normalization cdip_identifiers() applies in SQL, so a sheet number
    read off a title block and an identifier read off a note compare equal
    whatever separators the drafter used.
    """
    return re.sub(r"[^A-Z0-9]", "", token.upper())


_SIGNATURE = re.compile(r"^([A-Z]{1,3})(\d+)([A-Z]?)$")


def signature(normalized: str) -> tuple[str, int, bool] | None:
    """(prefix, digit count, trailing letter) — the SHAPE of a sheet number.

    "S1000" (from S-100.0) is ("S", 4, False); "S102A" is ("S", 3, True). A set
    numbers its sheets in one or two shapes, and a reference whose shape
    matches none of them is almost always something else — a column mark C3, a
    grid label, a code section — rather than a missing sheet.
    """
    m = _SIGNATURE.match(normalized)
    if not m:
        return None
    return m.group(1), len(m.group(2)), bool(m.group(3))


def _own_prefixes(pages: list[Page]) -> set[str]:
    """The letters this set's sheets carry: the table's, and a pair it does not list on
    MIN_OWN_PREFIX or more of them (VA San Diego's AE, SF, SJ, after the National CAD Standard)."""
    used = Counter(sig[0] for p in pages if p.sheet_number and (sig := signature(normalize(p.sheet_number))))
    return set(PREFIX_TO_DISCIPLINE) | {
        k for k, n in used.items() if len(k) == 2 and n >= MIN_OWN_PREFIX and prefix_discipline(k)
    }


def page_label(page: Page) -> str:
    """How a reader names a page: its sheet number, else its combined page."""
    if page.sheet_number:
        return page.sheet_number
    if page.combined_page_number is not None:
        return f"page {page.combined_page_number}"
    return f"page {page.page_number}"


def fingerprint(check_type: str, *parts: str) -> str:
    """Identity of a FINDING, not of its wording.

    Built from the check and the identifiers involved, so the same gap found by
    two scans is one row — a dismissed candidate stays dismissed, an accepted
    one is not proposed again. The model's wording changes every time it is
    asked and must never be part of this.
    """
    body = "|".join([check_type, *parts])
    return f"{check_type}:{hashlib.sha256(body.encode()).hexdigest()[:24]}"


def _upper(text: str) -> str:
    """text.upper() with the same length, so a match's offsets point into the
    original text: "ﬂ" uppercases to "FL", and every quote after it on a
    signage sheet came out a few letters to the right (a Braille note quoted
    as the open item, A-764)."""
    up = text.upper()
    return up if len(up) == len(text) else "".join(c if len(c.upper()) != 1 else c.upper() for c in text)


def _quote(text: str, start: int, end: int, limit: int = 220) -> str:
    """The line holding a match, trimmed around it — what a reviewer reads."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    line = text[line_start:line_end]
    if len(line) <= limit:
        return " ".join(line.split())
    # Window around the match inside an overlong line.
    rel = start - line_start
    lo = max(0, rel - limit // 2)
    window = line[lo : lo + limit]
    return ("…" if lo > 0 else "") + " ".join(window.split()) + "…"


def _evidence(page: Page, chunk: Chunk, quote: str, role: str = "finding",
              term: str | None = None, near: str | None = None) -> dict:
    """One piece of evidence. `term` is the exact words printed on the sheet
    (F6.0, RTU-3, TBD) and `near` a second word that must be close to it
    (the 100 of "RTU-3 100 MBH"): `rfi_pinpoint` finds them on the page and
    shrinks the box from the whole chunk — which on JETRIGHT spanned most of
    the sheet, so every package said "NOT pinpointed" — to the words
    themselves. Both are internal (`_`) and removed before anything is saved."""
    item = {
        "documentId": page.document_id,
        "pageNumber": page.page_number,
        "combinedPageNumber": page.combined_page_number,
        "sheetNumber": page.sheet_number,
        "bbox": chunk.bbox,
        "chunkId": chunk.id,
        "quote": quote,
        "role": role,
    }
    if chunk.ocr:
        item["source"] = "ocr"
    if term:
        item["_term"] = term
    if near:
        item["_near"] = near
    return item


def _one_per_page_first(evidence: list[dict]) -> list[dict]:
    """Up to MAX_EVIDENCE pieces, every page once before any page twice. Pure.
    9358's S8.13 is called out on five sheets; in reading order three pieces were
    S1.2B's and S1.2A, the sheet a bidder asked about, was left out."""
    seen: set = set()
    first, more = [], []
    for e in evidence:
        key = (e.get("documentId"), e.get("pageNumber"))
        (more if key in seen else first).append(e)
        seen.add(key)
    return (first + more)[:MAX_EVIDENCE]


def _where(evidence: list[dict]) -> str:
    """ "S-201 and S-202" — the places a finding was seen, for a template."""
    labels: list[str] = []
    for item in evidence:
        if item.get("role") != "finding":
            continue
        label = item["sheetNumber"] or (
            f"page {item['combinedPageNumber']}"
            if item["combinedPageNumber"] is not None
            else f"page {item['pageNumber']}"
        )
        if label not in labels:
            labels.append(label)
    if not labels:
        return "the drawings"
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " and " + labels[-1]


# --- Check 1: dangling sheet references --------------------------------------

# The area suffix ("S2.30-B", "S101P") is part of the number; a suffix the
# next word starts ("S2.30-AREA") is not.
_SHEET_TOKEN = r"([A-Z]{1,2}-?\d{1,4}(?:\.\d{1,3}){0,2}(?:-?[A-Z]{1,3}(?![A-Z]))?(?:-[A-Z]{1,3}(?![A-Z]))*)"

# "5/S-501", "A/S501": a detail callout. The lookbehind requires the callout
# number to stand on its own. Without it a material grade reads as a callout:
# "ASTM A36/A572" is detail 36 on sheet A572 — right shape, real discipline
# prefix — and becomes "sheet A572 referenced but not in the set".
_DETAIL_CALLOUT = re.compile(r"(?<![A-Z0-9/.])(\d{1,2}|[A-Z]\d?)\s*/\s*" + _SHEET_TOKEN + r"(?![A-Z0-9/])")

# "SEE S-501", "REFER TO SHEET A-301", "SEE DETAIL 4 ON S-501". "COVER SHEET
# L000" and "TITLE SHEET G001" are a sheet's NAME followed by its number — the
# UT Law drawing index lists "COVER SHEET L000", which read as a pointer to a
# missing sheet.
_KEYWORD_REF = re.compile(
    r"(?<!COVER\s)(?<!TITLE\s)(?<!KEY\s)\b(?:SEE|REFER\s+TO|REF\.?|REFERENCE|ON|SHEETS?|SHT\.?|DWG\.?|DRAWING)\s+"
    r"(?:(?:SHEETS?|SHT\.?|DWG\.?|DRAWING)\s+)?"
    r"(?:(?:DETAIL|DET\.?|SECTION|SECT\.?)\s+[A-Z0-9]{1,3}\s+(?:ON\s+)?(?:SHEETS?\s+)?)?"
    + _SHEET_TOKEN
    + r"(?![A-Z0-9])"
)


# "S400x-1 SERIES" (9361); "REFERENCE SHEET I-100'S" is I-101A, I-101B ... (8981),
# "REFER TO M200 SHEETS" is M201N, M202N ... (8595)
_SERIES_AFTER = re.compile(r"(?:-\d{1,2})?\s+(?:SERIES|SHEETS)\b|['\u2019]S\b")
# "REFERENCE A-800 SHEETS", "REFERENCE SHEET A-800'S": 8238's A-801 to A-803, which A-301 calls "SHEET A-800".
_SERIES_NAME = re.compile(r"\b([A-Z]{1,2}-?\d{2,4})(?:\s+(?:SERIES|SHEETS)\b|['\u2019]S\b)")
# "SEE S400 AND S401": a sheet listed after a pointed one is pointed at too.
_LIST_NEXT = re.compile(r"\s*(?:,|&|\bAND\b|\bOR\b)\s*(?:SHEETS?\s+)?" + _SHEET_TOKEN + r"(?![A-Z0-9/])")


# The building code's frontage formula, "If = [F/P - 0.25] W/30", on a code sheet: never detail F on sheet P-0.25.
_FRONTAGE = re.compile(r"F\s*/\s*P\s*-\s*0?\.25")
_REFER_MEANT = re.compile(r"\bREFERENCE\s+OR\s+REFER\s+TO\s*$")


def sheet_references(text: str) -> list[tuple[str, int, int]]:
    """Every (raw sheet token, start, end) the text POINTS AT.

    Only references with a pointer around them — a callout slash or a word like
    SEE — count. A bare "S-501" in a title block or a sheet index is the sheet
    naming itself or listing the set, not a reference.
    """
    upper = text.upper()
    found: list[tuple[str, int, int]] = []
    seen: set[int] = set()
    for pattern in (_DETAIL_CALLOUT, _KEYWORD_REF):
        for m in pattern.finditer(upper):
            token_start = m.start(2) if pattern is _DETAIL_CALLOUT else m.start(1)
            token = m.group(2) if pattern is _DETAIL_CALLOUT else m.group(1)
            if token_start in seen or _FRONTAGE.fullmatch(m.group(0)):
                continue
            seen.add(token_start)
            # "REFER TO S0000 SERIES SHEETS": a run of sheets, not one sheet.
            if _SERIES_AFTER.match(upper, m.end()):
                continue
            # An abbreviation's meaning beside the sheet index: "REF." / "REFERENCE OR REFER TO" / "C1.07.09".
            if _REFER_MEANT.search(upper[max(0, token_start - 30) : token_start]):
                continue
            found.append((token, m.start(), m.end()))
            if pattern is _KEYWORD_REF:
                end = m.end()
                while (n := _LIST_NEXT.match(upper, end)) and n.start(1) not in seen:
                    seen.add(n.start(1))
                    end = n.end()
                    if not _SERIES_AFTER.match(upper, end):
                        found.append((n.group(1), n.start(1), end))
    return found


# A callout bubble's text layer: the detail number on one line and its sheet
# under it ("1" over "S8.13"), with no slash. Madison 9358's plans call out
# 1/S8.13 a dozen times this way and S8.13 was never issued (bidder RFI, Add. 2
# Q7). Used by the missing-sheet check only, never on the index page: a sheet
# index of numbered rows ("1" over "G0.1") looks the same.
_STACKED_CALLOUT = re.compile(r"(?m)^[ \t]*\d{1,2}[ \t]*\n[ \t]*" + _SHEET_TOKEN + r"[ \t]*$")


def stacked_references(text: str) -> list[tuple[str, int, int]]:
    """(token, start, end) of every stacked detail callout. Pure."""
    # A bare token ("L5", "F2A") under a number is a tag or a mark; a sheet a
    # callout points at is written with a dot or a hyphen, or two letters and three digits
    # (VA San Diego: "17" over "AE630", a sheet never issued; bidder RFI 8417922).
    return [
        (m.group(1), m.start(1), m.end(1))
        for m in _STACKED_CALLOUT.finditer(text.upper())
        if "." in m.group(1) or "-" in m.group(1) or re.match(r"[A-Z]{2}\d{3}", m.group(1))
    ]


# A drawing list / sheet index heading. The index is the ISSUED SET: a sheet it
# lists exists whether or not it was uploaded here.
_INDEX_HEADING = re.compile(
    r"\b(?:SHEET|DRAWING)S?\s+(?:INDEX|LIST)\b|\bINDEX\s+(?:OF|TO)\s+(?:DRAWINGS|SHEETS)\b|\bLIST\s+OF\s+(?:DRAWINGS|SHEETS)\b"
    r"|(?m:^[ \t]*INDEX[ \t]*$)"  # Cooper ISD G101's whole title
)
_BARE_SHEET = re.compile(r"(?<![A-Z0-9/.-])" + _SHEET_TOKEN + r"(?![A-Z0-9/])")
# Sheet numbers a page must list before it counts as the index rather than a
# note that mentions one.
MIN_INDEX_ENTRIES = 5


def index_page_ids(chunks: list[Chunk]) -> set[str]:
    """Pages carrying the project's sheet index: an index heading and at least
    MIN_INDEX_ENTRIES sheet numbers on the page."""
    by_page: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        by_page.setdefault(chunk.page_id, []).append(chunk)
    out = set()
    for page_id, page_chunks in by_page.items():
        text = "\n".join(c.text.upper() for c in page_chunks)
        if _INDEX_HEADING.search(text) and len(set(_BARE_SHEET.findall(text))) >= MIN_INDEX_ENTRIES:
            out.add(page_id)
    return out


_INDEX_ENTRY = re.compile(r"^\s*\|?\s*" + _SHEET_TOKEN + r"(?:\s|\||$)")


def without_index_entries(text: str) -> str:
    """The text with the drawing index's entries removed: a line starting with
    a sheet number ("A1.26 STOREFRONT SCHEDULE", "| A1.26 | STOREFRONT
    SCHEDULE |") and the title line under a bare sheet number. What is left —
    a heading printed beside the index — still counts."""
    lines = text.splitlines()
    keep = []
    for i, line in enumerate(lines):
        upper = line.upper()
        if _INDEX_ENTRY.match(upper):
            continue
        if i and _BARE_SHEET.fullmatch(lines[i - 1].strip().upper()):
            continue
        keep.append(line)
    return "\n".join(keep)


def sheet_index(pages: list[Page], chunks: list[Chunk]) -> set[str] | None:
    """Every sheet the project's SHEET INDEX lists, normalized — or None when
    no index page was uploaded."""
    lists = sheet_index_lists(pages, chunks)
    return set().union(*lists.values()) if lists else None


def sheet_index_lists(pages: list[Page], chunks: list[Chunk]) -> dict[str, set[str]]:
    """What each index page lists, by page id: a discipline's first sheet may print a list of its own.

    The index page is the one whose text carries an index heading; every
    sheet-shaped token on that page with a discipline prefix counts. A cover
    sheet often splits its index across several chunks, so the PAGE is read,
    not only the chunk with the heading."""
    by_page: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        by_page.setdefault(chunk.page_id, []).append(chunk)
    lists: dict[str, set[str]] = {}
    letters = _own_prefixes(pages)
    for page_id, page_chunks in by_page.items():
        if not any(_INDEX_HEADING.search(c.text.upper()) for c in page_chunks):
            continue
        tokens = set()
        for c in page_chunks:
            text = c.text.upper()
            # A sheet number with a pointer before it ("SEE A-301") is a
            # reference made on the cover sheet, not an entry in its list.
            # By POSITION: the same sheet may also be listed in the index.
            pointed = {end - len(token) for token, _, end in sheet_references(text)}
            for m in _BARE_SHEET.finditer(text):
                ref = normalize(m.group(1))
                sig = signature(ref)
                if m.start(1) in pointed:
                    continue
                if sig and sig[0] in letters:
                    tokens.add(ref)
        if len(tokens) >= MIN_INDEX_ENTRIES:
            lists[page_id] = tokens
    return lists


def dropped_from_index(ref: str, lists: dict[str, set[str]], known: set[str]) -> tuple[str, str] | None:
    """(page listing `ref`, page whose list leaves it out), when the second lists sheets of the same letters numbered
    both below and above it and every one of them was uploaded: the set was issued without it. Sioux Falls' MH000 lists
    MH401, the cover's index goes MH103, MH501, and the answer to bidder question 74 was "not part of the bid". Pure."""
    prefix = signature(ref)[0]
    number = lambda s: int(re.search(r"\d+", s).group())
    listing = next((p for p, sheets in lists.items() if ref in sheets), None)
    for page, sheets in lists.items():
        own = {s for s in sheets if signature(s)[0] == prefix}
        if listing and ref not in sheets and own <= known and \
                any(number(s) < number(ref) for s in own) and any(number(s) > number(ref) for s in own):
            return listing, page
    return None


# Parks S001: "LOADS (TAKEN FROM S301 ANGUS YOUNG DWGS DATED 7/19/2013)" — a sheet
# of an older set by another firm, not one this set should contain.
_DATED_SET = re.compile(r"\b(?:DWGS?|DRAWINGS?)\s+DATED\b")
# A symbols legend shows a sample callout beside its label (8027 A001:
# "DETAIL REFERENCE" / "MATCH LINE" / "A1 / A112"); the sheet is an example.
_LEGEND_LABEL = re.compile(
    r"(?m)^[ \t]*(?:(?:DETAIL|SECTION|ELEVATION)\s+(?:REFERENCE|TAG|CALLOUT|SYMBOL|INDICATOR|MARKER)S?|MATCH\s*LINE|"
    # Solon A000: "TAG REFERENCES" / "CORRESPONDING" / "VIEW" / "A1 / A112"
    r"TAG\s+REFERENCES)[ \t:]*$"
)


# "1/A101" beside the sample "X/AXXX" is a plan's own list of symbols (Cooper ISD A201, A901). Only a callout:
# "SEE SCHEDULE SHEET A302" in the same list is a pointer.
_SYMBOLS_LEGEND = re.compile(r"(?m:^[ \t]*X{1,2}/[A-Z]{1,2}X{2,}[ \t]*$)")


def set_incomplete(pages: list[Page], chunks: list[Chunk], discipline: str) -> bool:
    """Whether the sheet index lists a sheet of this discipline that was not uploaded, so
    nothing may be called absent from its drawings."""
    known = {normalize(n) for p in pages for n in (p.sheet_number, *(p.region_text or "").split()) if n}
    # An index page's other text holds tokens like "S1"; a sheet has as many digits as the set's own,
    # and may be listed without its package suffix (S4010 for S4010-1).
    shapes = {s[:2] for p in pages if p.discipline == discipline and p.sheet_number and (s := signature(normalize(p.sheet_number)))}
    return any(signature(ref) and signature(ref)[:2] in shapes and not any(k.startswith(ref) for k in known)
               for ref in sheet_index(pages, chunks) or ())


def _line_at(text: str, start: int, end: int) -> str:
    return text[text.rfind("\n", 0, start) + 1 : (text.find("\n", end) + 1 or len(text) + 1) - 1]


_PACKAGE_SUFFIX = re.compile(r"-(\d{1,2})$")
_PACKAGE_AFTER = re.compile(r"-(\d{1,2})(?![\d.])")


# "SEE H/DS1", "SHEET S1 FOR FOOTING SCHEDULE", "PER DETAIL D/DS3": a pointer word leads the reference, so a
# short token is a sheet and not a mark. "SEE DETAILS A/DS1 AND B/DS1" lists on.
_SHORT_SHEET = r"([A-Z]{1,2}-?\d{1,2})(?![\w/-]|\.\d)"
_SHORT_REF = re.compile(
    r"\b(?:SEE|REFER(?:ENCE)?(?:\s+TO)?|REF\.?|PER|DETAILS?|DET\.?)\s+(?:[A-Z]+\s+){0,2}(?:\d{1,2}|[A-Z])\s*/\s*"
    # On one line: "REMOVED PER STRUC." over "SHEETS" over the next keynote's tag, "D5" (VA San Diego AE100B).
    + _SHORT_SHEET + r"|\bSHEETS?[ \t]+" + _SHORT_SHEET
)
_SHORT_NEXT = re.compile(r"\s*(?:,|&|\bAND\b|\bOR\b)\s*(?:\d{1,2}|[A-Z])\s*/\s*" + _SHORT_SHEET)
# Different short sheet numbers a set must point at before they are a leftover numbering. Over 18 sets
# no other has more than two (a series name and another project's sheet).
MIN_OLD_NUMBERS = 3


def old_numbering(pages: list[Page], chunks: list[Chunk]) -> list[Finding]:
    """Notes that still name the set's sheets by an earlier, shorter numbering: Madison 9740 (S101, S501 ...)
    says "SEE A/DS1", "SHEET S1 FOR FOOTING SCHEDULE", "REFER TO 8/DA4". One finding for the whole set. Pure."""
    by_page = {p.id: p for p in pages}
    known = {normalize(p.sheet_number) for p in pages if p.sheet_number}
    # A number the title-block step could not file ("Dwg of SP1") is still in its box.
    boxes = {normalize(w) for p in pages for w in (p.region_text or "").split()}
    fewest: dict[str, int] = {}  # discipline -> digits of its shortest sheet number
    for sig in filter(None, map(signature, known)):
        d = prefix_discipline(sig[0])
        fewest[d] = min(sig[1], fewest.get(d, 99))
    hits: dict[str, list[dict]] = {}
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None or chunk.ocr:
            continue
        upper = _upper(chunk.text)
        for m in _SHORT_REF.finditer(upper):
            found = [(m[1] or m[2], m.start(), m.end())]
            while n := _SHORT_NEXT.match(upper, found[-1][2]):
                found.append((n[1], n.start(1), n.end()))
            for token, start, end in found:
                ref = normalize(token)
                sig = signature(ref)
                if ref in known or ref in boxes or not sig or sig[1] >= fewest.get(prefix_discipline(sig[0]), 0):
                    continue
                hits.setdefault(ref, []).append(_evidence(page, chunk, _quote(chunk.text, start, end), term=token))
    if len(hits) < MIN_OLD_NUMBERS:
        return []
    names = ", ".join(sorted(hits))
    # One place per old number first, so the evidence shows as many of them as it can.
    evidence = _one_per_page_first([e for _, es in sorted(hits.items()) for e in es[:1]]
                                   + [e for _, es in sorted(hits.items()) for e in es[1:]])
    where = _where(evidence)
    return [Finding(
        check_type="dangling_reference",
        fingerprint=fingerprint("dangling_reference", "old-numbering"),
        confidence="high",
        subject=f"Notes refer to sheets by numbers the set does not use ({names})",
        question=(
            f"Notes on {where} send the reader to sheets {names}, but no sheet in the set has these numbers; its sheets "
            f"are numbered like {evidence[0]['sheetNumber']}. They look like an earlier sheet numbering. Please correct these references to the sheets and details issued."
        ),
        evidence=evidence,
        facts={"missingSheet": names, "referencedFrom": where},
    )]


def dangling_references(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    """A sheet the drawings point at that is not in the ISSUED set.

    "Not uploaded here" is not "not issued", and only the second is an RFI:
    the first is answered by uploading the rest of the set. The project's own
    SHEET INDEX is what tells them apart, so a reference becomes a finding only
    when an index was uploaded and does NOT list the sheet. A sheet the index
    lists, and every reference in a project with no index, goes to the notes
    as "not uploaded" — the client's test returned references to ramp
    sections (A5.14) and an enlarged plan (A3.31) that were part of the set
    and simply not in the upload."""
    notes: list[str] = []
    live = [p for p in pages if p.sheet_number]
    if len(live) < MIN_KNOWN_SHEETS:
        notes.append(
            "Sheet-reference check skipped: fewer than "
            f"{MIN_KNOWN_SHEETS} sheet numbers have been read for this project, so "
            "there is no set to check references against. Mark the title block "
            "region first."
        )
        return [], notes

    known = {normalize(p.sheet_number) for p in live if p.sheet_number}
    shapes = {signature(k)[1:] for k in known if signature(k)}  # (digits, trailing)
    digit_counts = {shape[0] for shape in shapes}
    prefixes = {signature(k)[0] for k in known if signature(k)}
    digits_by_prefix: dict[str, set[int]] = {}
    for k in known:
        sig = signature(k)
        if sig:
            digits_by_prefix.setdefault(sig[0], set()).add(sig[1])
    # A set that writes every sheet of a letter with a dot (S1.1A, S8.10) does
    # not write "S174": that is a product code ("RUBBER SHEET / S174 SMOKE" in a
    # finish legend), not a sheet the drawings point at.
    dotted = {
        prefix for prefix in prefixes
        if all("." in p.sheet_number for p in live if (signature(normalize(p.sheet_number)) or ("",))[0] == prefix)
    }
    # How the set writes each letter's sheets: a stacked callout must use the
    # same mark (S8.13 in a set of S8.10s; never "L-4", a sink tag, in a set
    # of L1 and L 100).
    marks_by_prefix: dict[str, set[str]] = {}
    for p in live:
        sig = signature(normalize(p.sheet_number))
        if sig:
            marks_by_prefix.setdefault(sig[0], set()).update(c for c in ".-" if c in p.sheet_number)
    letters = _own_prefixes(pages)
    index_pages = index_page_ids(chunks)
    # Per word, so a reference must stand alone: "S400" is not in "S4000-1".
    title_block_text = " ".join(normalize(w) for p in pages for w in (p.region_text or "").split())
    unread = sum(1 for p in pages if not p.sheet_number)
    # A set numbering its package after the sheet (9361's "A1007-A-1", phase 1):
    # "SEE SHEET A0010-2" points into phase 2, another package's set.
    packages = {m[1] for p in live if (m := _PACKAGE_SUFFIX.search(p.sheet_number))}
    # Each sheet's number as a VALUE, package suffix off: "S010" is S0010 with a
    # zero dropped, not an old number (9361 writes both).
    by_value = {
        (m[1], int(m[2]), m[3])
        for p in live
        if (m := _SIGNATURE.match(normalize(_PACKAGE_SUFFIX.sub("", p.sheet_number))))
    }

    by_page = {p.id: p for p in pages}
    hits: dict[str, list[dict]] = {}
    raw_form: dict[str, str] = {}
    off_pattern: set[str] = set()
    older_set: set[str] = set()
    renumbered: set[str] = set()
    examples = 0

    # "ON T-600" over "SERIES", another column's words between them, beside a whole "T-600 SERIES" (7528).
    series = {normalize(m[1]) for c in chunks for m in _SERIES_NAME.finditer(c.text.upper())}
    ocr_only = 0
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None:
            continue
        if chunk.ocr:
            # OCR may never NAME a missing sheet: one misread glyph mints a
            # sheet number nobody issued ("FP0.O1", "1/16 in" read "l/i6" -> I6
            # on JETRIGHT). Counted, so the note can say it was left out.
            ocr_only += len(sheet_references(chunk.text))
            continue
        refs = [(*r, False) for r in sheet_references(chunk.text)]
        if chunk.page_id not in index_pages:
            taken = {end for _, _, end, _ in refs}
            refs += [(*r, True) for r in stacked_references(chunk.text) if r[2] not in taken]
        for token, start, end, stacked in refs:
            ref = normalize(token)
            sig = signature(ref)
            # "REF. A300S": the A-300 sheets, its apostrophe left out (Cooper ISD A401).
            if sig is None or ref in known or ref in series or re.search(r"\d00S$", ref):
                continue
            prefix, digits, trailing = sig
            if prefix in dotted and "." not in token:
                continue
            # A letter no sheet of the set carries is a table row under its row
            # number ("5" over "FS-110", a 110-inch screen: 9610).
            if stacked and not (any(c in token for c in marks_by_prefix.get(prefix, ""))
                                or (not marks_by_prefix.get(prefix, ".") and token.isalnum())):
                continue
            # A set that never writes a dot in this letter's sheets does not
            # start now: "[F/P-0.25]W/30" is a code formula (9610), and
            # "S521.00" is S-521 under its old number, found by the others (8981).
            if "." in token and "." not in marks_by_prefix.get(prefix, "."):
                continue
            # The shape guard: "5/C3" is a column mark in a set numbered
            # S-101, not a missing sheet C3 — the DIGIT COUNT is what tells a
            # sheet from a mark. A trailing letter that differs ("S-501" in a
            # set numbered S-101P) is weaker evidence rather than none: it may
            # be a sheet from another package. It is kept, and marked low.
            if prefix not in letters:
                continue
            # A pointer at a sheet of a letter the set uses, numbered with 3+
            # digits but unlike its sheets, is an OLD sheet number: 9361's
            # details say "PER 15/S410" and "SEE S400" in a set numbered
            # S4000-1. Too long for a mark (C3), so kept, as medium.
            old_number = (
                not stacked and digits >= 3 and prefix in digits_by_prefix
                and digits not in digits_by_prefix[prefix]
            )
            if digits not in digit_counts and not old_number:
                continue
            # "SEE COLUMN SCHEDULE ON S-301.0": the sheet was split into S-301.1 to S-301.5 (7952).
            split = re.compile(re.escape(token.upper()[:-1]) + r"[1-9]") if re.search(r"\d\.0$", token) else None
            if split and sum(bool(split.fullmatch((p.sheet_number or "").upper())) for p in live) >= 2:
                continue
            # When the set HAS sheets of this prefix, the reference must be
            # numbered like them: JETRIGHT numbers its electrical sheets E2.01,
            # and "MECHANICAL DRAWING E2" matched only because the cover sheet
            # is T1.
            if prefix in digits_by_prefix and digits not in digits_by_prefix[prefix] and not old_number:
                continue
            if old_number:
                m = _SIGNATURE.match(ref)
                if (m[1], int(m[2]), m[3]) in by_value:
                    continue
                renumbered.add(ref)
            if (digits, trailing) not in shapes:
                off_pattern.add(ref)
            package = _PACKAGE_AFTER.match(chunk.text.upper(), end)
            if packages and package and package[1] not in packages:
                off_pattern.add(ref)
            # The sheet may be in the set with its number misread by the
            # classifier; its title block text would still carry it.
            if re.search(rf"(?<![A-Z0-9]){ref}(?!\d)", title_block_text):
                continue
            # One mention as a sheet of an older dated set speaks for every mention.
            if _DATED_SET.search(_line_at(chunk.text, start, end).upper()):
                older_set.add(ref)
                continue
            if _LEGEND_LABEL.search(chunk.text[max(0, start - 60) : end + 60].upper()) or (
                "/" in chunk.text[max(0, start - 3) : end]
                and _SYMBOLS_LEGEND.search(chunk.text[max(0, start - 60) : end + 60].upper())
            ):
                examples += 1
                continue
            quote = _quote(chunk.text, start, end)
            hits.setdefault(ref, []).append(_evidence(page, chunk, quote, term=token))
            raw_form.setdefault(ref, token)

    for ref in older_set:
        hits.pop(ref, None)
    if older_set:
        notes.append(
            f"Sheet-reference check: {len(older_set)} sheet(s) named as part of older dated drawings "
            f"({', '.join(sorted(older_set)[:12])}) are not expected in this set and were left out."
        )
    if examples:
        notes.append(f"Sheet-reference check: {examples} sample callout(s) in a symbols legend were left out.")
    lists = sheet_index_lists(pages, chunks)
    index = set().union(*lists.values()) if lists else None
    dropped = {ref: d for ref in hits if (d := dropped_from_index(ref, lists, known))}
    # One discipline's own index says nothing about the others: State Center's S001 lists S sheets only,
    # and P1.1 pointing at P5.2 is a sheet not uploaded.
    spoken = {s[0] for n in known if n in (index or ()) and (s := signature(n))}
    silent = {s[0] for n in known if (s := signature(n))} - spoken if len(spoken) == 1 else set()
    other_index = sorted(ref for ref in hits if ref not in (index or ()) and signature(ref)[0] in silent)
    if other_index:
        notes.append(
            f"Sheet-reference check: the drawings refer to {len(other_index)} sheet(s) not in this upload "
            f"({', '.join(raw_form[r] for r in other_index[:12])}{'…' if len(other_index) > 12 else ''}), and the sheet index "
            "uploaded does not cover their discipline, so none is proposed as an RFI. Upload the full drawing list to check them."
        )
        for ref in other_index:
            hits.pop(ref)
    not_uploaded = sorted(ref for ref in hits if ref not in dropped and (index is None or ref in index))
    if not_uploaded:
        shown = ", ".join(raw_form[r] for r in not_uploaded[:12]) + ("…" if len(not_uploaded) > 12 else "")
        if index is None:
            notes.append(
                f"Sheet-reference check: the drawings refer to {len(not_uploaded)} sheet(s) not in "
                f"this upload ({shown}). No sheet index (drawing list) was uploaded, so a sheet never issued "
                "cannot be told from one not uploaded, and none is proposed as an RFI. "
                "Upload the cover sheet with the drawing list, or the rest of the set, to check them."
            )
        else:
            notes.append(
                f"Sheet-reference check: {len(not_uploaded)} referenced sheet(s) are listed in the sheet index "
                f"but were not uploaded ({shown}). They are in the issued set, so they are not RFIs. Upload "
                "them to review what they show."
            )
    for ref in not_uploaded:
        hits.pop(ref)

    findings = old_numbering(pages, chunks)
    for ref, seen in sorted(hits.items()):
        evidence = _one_per_page_first(seen)
        token = raw_form[ref]
        prefix = signature(ref)[0]
        discipline = (prefix_discipline(prefix) or "other").replace("_", " ")
        if ref in renumbered:
            confidence = "medium"
        elif ref in off_pattern:
            # Right digits, different suffix from every sheet in the set:
            # plausibly another package's sheet rather than a missing one.
            confidence = "low"
        elif prefix in prefixes:
            # Other sheets of this discipline were uploaded and this one was
            # not: the strongest version of the finding.
            confidence = "high" if unread == 0 else "medium"
        else:
            # No sheet of this discipline is here at all — most likely it was
            # simply not uploaded, which is a note to the uploader, not an RFI.
            confidence = "low"
        where = _where(evidence)
        subject = f"Sheet {token} referenced but not in the drawing set"
        question = (
            f"{where} {'reference' if ' and ' in where else 'references'} sheet {token}, but sheet {token} is not listed in the "
            f"sheet index of the drawing set issued for this project. Please issue sheet "
            f"{token} or confirm the correct sheet reference."
        )
        if ref in dropped:
            listing, leaving = (page_label(by_page[p]) for p in dropped[ref])
            confidence = "medium"
            question = (
                f"{where} {'reference' if ' and ' in where else 'references'} sheet {token}. The sheet list on {listing} "
                f"includes {token}, but the sheet index on {leaving} does not and it is not in the drawing set. "
                f"Please issue sheet {token}, or confirm it was left out and where its information is shown."
            )
        findings.append(
            Finding(
                check_type="dangling_reference",
                fingerprint=fingerprint("dangling_reference", ref),
                confidence=confidence,
                subject=subject,
                question=question,
                evidence=evidence,
                facts={"missingSheet": token, "discipline": discipline, "referencedFrom": where},
            )
        )

    if unread:
        notes.append(
            f"{unread} page(s) have no sheet number read. A reference to one of "
            "them would look missing, so sheet-reference findings are medium confidence, not high."
        )
    if ocr_only:
        notes.append(
            f"Reference check: {ocr_only} sheet reference(s) were read only from text drawn as lines and "
            "were not checked. One misread character invents a sheet number, so OCR text never raises a "
            "missing-sheet RFI."
        )
    return _cap("dangling_reference", findings, notes), notes


# --- Check 2: marks missing from their schedule -------------------------------

_MARK = re.compile(r"^([A-Z]{1,3})(\d{1,3})([A-Z]?)$")
_SCHEDULE_WORD = re.compile(r"\bSCHEDULE\b", re.I)
# One LINE of words before SCHEDULE: `\s` crossed line breaks, so a finish
# schedule whose previous line read "SMOOTH FINISH" became the "SMOOTH FINISH
# CONCRETE FINISH SCHEDULE" — a heading no drawing carries, quoted in an RFI.
_SCHEDULE_TITLE = re.compile(r"((?:[A-Z][A-Z/&-]*[ \t]+){0,4}SCHEDULE)\b")


def _mark_parts(identifier: str) -> tuple[str, int, bool] | None:
    m = _MARK.match(identifier)
    if not m:
        return None
    return m.group(1), len(m.group(2)), bool(m.group(3))


def _mark_pattern(mark: str, dotted: bool = False) -> re.Pattern:
    """Find a normalized mark in raw text, however it was separated: PC4, PC-4.

    Never with a dot straight after the LETTERS. `cdip_identifiers` strips
    every separator, so the grid line F.7 — bubbled on every plan of a set — is
    indexed as F7, exactly the shape of a mark. A full scan of 423 client pages
    proposed "Mark F7 missing from the concrete finish schedule" with four
    sheets of evidence, every one of them the grid bubble.

    A dot BETWEEN DIGITS is allowed only when `dotted`: the family's own
    schedule writes its marks that way. JETRIGHT's footing schedule lists F5.0,
    F7.0, F11.0 and the plan tags F6.0 — a mark this pattern could never quote
    while it refused every dot, so the footing with no schedule entry (the
    first RFI a reviewer raised on that set) was invisible. A secondary grid
    line like B1.6 has the same shape, which is why the schedule has to vouch
    for it."""
    m = _MARK.match(mark)
    assert m, mark
    digits = m.group(2)
    if dotted:
        # Written the schedule's way: one dot between digits, never none — F10
        # on an architectural sheet is not F1.0 in a schedule of F5.0, F7.0.
        cuts = [digits[:i] + r"\." + digits[i:] for i in range(1, len(digits))]
        if not cuts:
            return re.compile(r"(?!x)x")  # a one-digit mark cannot carry a dot
        digits = "(?:" + "|".join(cuts) + ")"
    return re.compile(
        rf"(?<![A-Z0-9.]){m.group(1)}[- ]?{digits}{m.group(3)}(?![A-Z0-9]|\.\d)"
    )


def _writes_dotted(family: str, text: str) -> bool:
    """Whether `text` writes marks of `family` with a dot between digits
    (F5.0, F11.0B) — the schedule's own notation."""
    return re.search(rf"(?<![A-Z0-9.]){family}[- ]?\d+\.\d", text.upper()) is not None


# How far a schedule's rows may sit from its heading: the heading and the
# table are often separate text blocks (JETRIGHT's S1.02 prints "FOOTING
# SCHEDULE" 79pt above the block of F5.0 ... F7.0 rows), so a chunk holding
# only the heading would never count as a schedule. A table hangs below its
# heading; its columns may spread either side of a centred title.
SCHEDULE_BODY_BELOW_PT = 700.0
SCHEDULE_BODY_SIDE_PT = 400.0
# ...but only from a heading block that IS a heading: a title line or two. A
# chunk can be a whole cluster of a sheet (Leland S0.12: 2,724 x 649pt holding
# the KICKER BRACE ANGLE SCHEDULE, which lists lengths and no marks), and
# "under" that is half the sheet — its notes' ASTM A325 and an embed plate
# table's PLATE "A1" became the schedule's marks, and A8 "missing" from it.
SCHEDULE_HEADING_MAX_PT = (2 * SCHEDULE_BODY_SIDE_PT, 120.0)


def _under_heading(heading: dict | None, body: dict | None) -> bool:
    if not heading or not body:
        return False
    if heading["width"] > SCHEDULE_HEADING_MAX_PT[0] or heading["height"] > SCHEDULE_HEADING_MAX_PT[1]:
        return False
    hx0, hy0 = heading["x"], heading["y"]
    hx1, hy1 = hx0 + heading["width"], hy0 + heading["height"]
    bx0, by0 = body["x"], body["y"]
    bx1 = bx0 + body["width"]
    return (
        hy0 - 2 <= by0 <= hy1 + SCHEDULE_BODY_BELOW_PT
        and bx1 >= hx0 - SCHEDULE_BODY_SIDE_PT
        and bx0 <= hx1 + SCHEDULE_BODY_SIDE_PT
    )


# Words that make "... SCHEDULE" a pointer to a schedule rather than its
# heading: "FOR STUD RAIL SCHEDULE AND DETAILS SEE SHEET S5.131" is a note on a
# forming plan, and the plan is not the stud rail schedule.
_REFERENCE_WORDS = {"SEE", "REFER", "REF", "FOR", "PER", "TO", "IN", "ON", "FROM", "WITH"}
# Words a title carries that name no element.
_TITLE_FILLER = {"AND", "OF", "THE", "&", "/", "TYPICAL", "TYP", "TYP.", "SCHEDULE", "SCHEDULES"}
_POINTER_BEFORE = re.compile(r"\b(?:SEE|REFER\s+TO|REF\.?|PER)\s*$")
_SEE_AFTER = re.compile(r"^\W{0,3}(?:[A-Z]+\s+){0,3}(?:SEE|REFER|REF\.?)\b")
# A mark followed by one of these is a product designation, not a drawn
# element: "TYPE S-8 PAN HEAD STEEL SCREWS" is a screw, and was proposed as a
# door missing from the door schedule.
_FASTENER_AFTER = re.compile(
    r"^\W{0,3}(?:[A-Z#/.-]+\s+){0,4}(?:SCREWS?|BOLTS?|NAILS?|ANCHORS?|WASHERS?|RIVETS?|FASTENERS?|STAPLES?|PINS?|ELECTRODES?|WELDS?)\b"
    # ...or an insulation rating: "R-13 MIN.", "R-30 BATT INSULATION" sat
    # beside a railing schedule of R1..R6 and read as railings missing from it.
    r"|^\W{0,3}(?:MIN\b|MINIMUM|(?:[A-Z]+\s+){0,2}INSUL|BATT|C\.?I\.?\b|RIGID|CONTINUOUS\s+INSUL|THERMAL)"
    # ...or a steel section size: "L2 1/4X2 1/4X1/4" is an angle, "C12X20" a
    # channel, and neither is a mark in a schedule.
    r"|^(?:\s*\d+)?(?:\s*\d+/\d+)?\s*X\s*\d"
    # ...or a sheet-metal gauge or a galvanized coating: "G90 GALV.", "16 GA."
    r"|^\W{0,3}(?:GA\.?\b|GAUGE\b|GAGE\b|GALV|COATING\b)"
    # ...or a NEMA locking receptacle: "L16-30R" (7528), no luminaire L16.
    r"|^-\d{2}[RP]\b"
)

# A mark-shaped token in a FIRE-RATING LISTING is a listing number, not a drawn
# element: UT Law's rated-assembly sheets reprint UL text — "individual D900
# Series designs in the UL Fire Resistance Directory", "Design Nos. L501, G512
# or U305", "ULC Design W415" — and each read as a door, a light fixture or a
# wall type missing from its schedule. The list part lets "U300, U400, V400 or
# W400 Series" reach the word SERIES from any member.
_LISTED_ITEM = r"(?:[A-Z]{1,2}-?\d{2,4},?\s*(?:OR\s+|AND\s+|&\s*)?)"
_LISTING_BEFORE = re.compile(
    r"\bDESIGNS?\s*(?:NOS?\.?|NUMBERS?|#)?\s*" + _LISTED_ITEM + r"*$"
    # ...or a published standard: "ASTM C578", "ASTM C955", "AWS D11", "UL U419".
    r"|\b(?:ASTM|ANSI|AASHTO|CSA|AWS|ACI|AISC|NFPA|UL|ULC|ICC|ASHRAE|SMACNA)\s*" + _LISTED_ITEM + r"*$"
)
_LISTING_AFTER = re.compile(r"^\W{0,3}(?:(?:OR|AND|&)\s+)?" + _LISTED_ITEM + r"*SERIES\b")


# A mark printed as part of a larger label is not a drawn mark: "100-EL1" is
# room 100-EL1 (Elevator 1), "D6/A2.75" is detail D6 on sheet A2.75. Both read
# as marks missing from a schedule on Leland.
_ROOM_PREFIX = re.compile(r"\d[A-Z]?-$")
# "GRID C3", "GRID LINE C3": a grid intersection named in a note, not a column mark.
_GRID_PREFIX = re.compile(r"\bGRIDS?(?:\s+LINES?)?\s+$")
_DETAIL_ON_SHEET = re.compile(r"^\s*/\s*[A-Z]{1,2}-?\d")


def part_of_other_label(upper: str, start: int, end: int) -> bool:
    """Whether the token at upper[start:end] is the tail of a room number, a
    grid intersection named after GRID, or the detail half of a detail/sheet
    callout. Pure."""
    return bool(_ROOM_PREFIX.search(upper[max(0, start - 6) : start])
                or _GRID_PREFIX.search(upper[max(0, start - 16) : start])
                or _DETAIL_ON_SHEET.match(upper[end : end + 12]))


# "KICKER -SEE S1.3-6" points at something; it is not a use of mark S1.3.
_REFERENCE_BEFORE = re.compile(r"\b(?:SEE|REFER(?:\s+TO)?|REF\.?|PER)\s*[-:]?\s*$")


def referenced(upper: str, start: int) -> bool:
    """Whether the token starting at `start` follows SEE / REFER TO / PER, alone or later in
    a list of sheets ("REFER TO SHEETS AD111 AND A112"). Pure."""
    return bool(_REFERENCE_BEFORE.search(upper[max(0, start - 16) : start])) or any(
        s == start and s + len(token) == end for token, s, end in sheet_references(upper))


# A detail or drawing NUMBER: "D6/A3.11", or a sheet number beside it
# ("A2.87 D6", "D6 A2.91" — the two halves of a callout bubble). Leland's
# architect numbers every drawing by its zone on the sheet (A1..E6), so "D6"
# on forty sheets was reported as a door the door schedule (D1-D5) lacks.
_CALLOUT_SHEET = r"[A-Z]{1,2}-?\d{1,2}\.\d{2,3}(?:\.\d{2})?(?:-[A-Z]{1,2})?"
_DETAIL_ID = re.compile(
    rf"(?<![\w./-])([A-Z]\d{{1,2}})(?:\s*/\s*{_CALLOUT_SHEET}|\s+{_CALLOUT_SHEET}(?![\w.]))"
    rf"|(?<![\w./-]){_CALLOUT_SHEET}\s+([A-Z]\d{{1,2}})(?![\w./])"
    # or a detail's own title, its scale line above it: '3/4" = 1'-0"' over "C8 SECTION" (VA Salem S402)
    r"|=\s*1'\s*-\s*0\"\s*\n\s*([A-Z]\d{1,2})\s+(?:SECTION|DETAIL|ELEVATION)S?\b"
)


def detail_ids(texts) -> set[str]:
    """Every token the project uses as a detail number somewhere. Pure."""
    out: set[str] = set()
    for text in texts:
        for m in _DETAIL_ID.finditer(text.upper()):
            out.add(m.group(1) or m.group(2) or m.group(3))
    return out


# A catalogue part or a material grade is not a drawn mark. Leland S7.00 calls
# for "SIMPSON A34" (a Simpson Strong-Tie framing angle) and S0.11's EPOXY
# ANCHOR SCHEDULE says "FROM EITHER A307 OR A36 STEEL" (ASTM grades), so A34
# and A35 read as anchors missing from an anchor schedule of A36, A307, A615.
_MAKER_BEFORE = re.compile(
    r"\b(?:SIMPSON|STRONG-?\s?TIE|HILTI|USP|MITEK|DEWALT|POWERS|RED\s?HEAD|HALFEN|JORDAHL|"
    r"DAYTON(?:\s+SUPERIOR)?|MEADOW\s?BURKE|WILLIAMS|ITW|RAMSET)\s*(?:MODEL\s+|NO\.?\s*|#)?$"
    # ...or a material standard, alone or as the head of a list: "ASTM A307 OR A36".
    r"|\bASTM\s*(?:[A-Z]\d{2,4}\s*(?:,|OR|AND|&|/)\s*)*$"
)
_GRADE_AFTER = re.compile(
    r"^\s*(?:(?:,|OR|AND|&|/)\s*[A-Z]\d{2,4}\s*)*(?:STEEL|GRADE|GR\.?\s*\d|MATERIAL|PLATES?\b|RODS?\b|REBAR|REINFORC)"
)
_MARK_TOKEN = re.compile(r"(?<![\w./-])([A-Z]{1,3}-?\d{1,4}[A-Z]?)(?![\w/])")


# "L1, L2 = LENGTH OF SPANS", "L1 AND L2 ARE SPAN LENGTHS" (7952's slab and beam details): a
# length's symbol, no lintel missing from the lintel schedule.
_LENGTH_SYMBOLS = re.compile(
    r"\b([A-Z]\d(?:\s*(?:,|AND|&)\s*[A-Z]\d)*)\s*(?:=|ARE|IS)\s+(?:THE\s+)?(?:CLEAR\s+)?(?:SPAN\s+)?LENGTHS?\b")


def length_symbols(texts) -> set[str]:
    """The symbols a note defines as lengths. Pure."""
    return {s for t in texts for m in _LENGTH_SYMBOLS.finditer(t.upper()) for s in re.findall(r"[A-Z]\d", m.group(1))}


_LONG_MODEL = re.compile(r"(?<![A-Z0-9-])[A-Z0-9]+(?:-[A-Z0-9]+){4,}(?![A-Z0-9-])")


def catalogue_ids(texts) -> set[str]:
    """Every mark-shaped token (normalized) the project prints as a
    manufacturer's model or a material grade somewhere. Pure."""
    out: set[str] = set()
    for text in texts:
        upper = text.upper()
        for m in _MARK_TOKEN.finditer(upper):
            if _MAKER_BEFORE.search(upper[max(0, m.start() - 30) : m.start()]) or _GRADE_AFTER.match(upper[m.end() : m.end() + 40]):
                out.add(normalize(m.group(1)))
        # A piece of a long hyphenated model: a heat exchanger's "SI-H-5-DW-SE150-D" (Sioux Falls PP601) is no mark SE150.
        for m in _LONG_MODEL.finditer(upper):
            parts = m.group().split("-")
            out.update(parts, map("".join, zip(parts, parts[1:])))
    return out


# A plan legend shows a sample of each symbol beside its label: 9361's foundation
# legend prints "ISOLATED FOOTING MARK, REFER TO ISOLATED FOOTING SCHEDULE … F30"
# and F30 is nobody's footing.
_LEGEND_DEFINITION = re.compile(r"\bMARK,?\s+(?:REFER\s+TO|SEE)\b")
LEGEND_WINDOW = 200
# ACI 318 exposure classes (F0-F3, S0-S3, W0-W2, C0-C2): "CORROSION EXPOSURE
# SHALL BE F0, S0, W0, AND C0" lists no column C0.
_EXPOSURE_CLASS = re.compile(r"[FSWC]-?[0-3]")
_EXPOSURE_WORD = re.compile(r"\bEXPOSURE\b")


def legend_sample(upper: str, start: int, end: int) -> bool:
    """Whether the mark at upper[start:end] is a legend's sample or an exposure class."""
    if _LEGEND_DEFINITION.search(upper[max(0, start - LEGEND_WINDOW) : end + LEGEND_WINDOW]):
        return True
    return bool(_EXPOSURE_CLASS.fullmatch(upper[start:end])
                and _EXPOSURE_WORD.search(upper[max(0, start - 100) : end + 100]))


def in_listing(upper: str, start: int, end: int) -> bool:
    """Whether the token at upper[start:end] is a fire-rating listing number."""
    return bool(_LISTING_BEFORE.search(upper[max(0, start - 60) : start])
                or _LISTING_AFTER.match(upper[end : end + 60]))


def schedule_titles(text: str) -> list[str]:
    """Every schedule HEADING in `text` — "PILE CAP SCHEDULE", never the
    "FOR STUD RAIL SCHEDULE … SEE SHEET S5.131" that points somewhere else.
    A title whose own words include a pointer word, or that is followed by
    SEE / REFER, is a reference and is left out."""
    upper = text.upper()
    titles = []
    for m in _SCHEDULE_TITLE.finditer(upper):
        words = m.group(1).split()
        if any(w.strip(".,:") in _REFERENCE_WORDS for w in words[:-1]):
            continue
        if _SEE_AFTER.match(upper[m.end() : m.end() + 60]):
            continue
        if _POINTER_BEFORE.search(upper[max(0, m.start() - 20) : m.start()]):
            continue  # "ROLL UP GARAGE DOOR, SEE\nDOOR SCHEDULE": the pointer is on the line before
        titles.append(" ".join(words))
    return titles


def title_names_family(title: str, family: str) -> bool:
    """Whether a schedule's title is about marks of `family`.

    The letters of a mark family are the initials of what it marks: PC is a
    PILE CAP, SR a STUD RAIL, SW a SHEAR WALL, C a COLUMN, D a DOOR. So the
    family must be the initials of consecutive title words, or spelled in
    order inside one word ("DECON STUDRAIL SCHEDULE" for SR). Without it a
    forming plan's LEVEL SCHEDULE became the schedule SR-25 was "missing"
    from, and a DOOR SCHEDULE the one a screw type was "missing" from. A
    family a title does not name — a lighting schedule of A1, B2 fixtures —
    is a missed finding, the direction an error here is allowed to fall.
    """
    words = [w.strip(".,:()") for w in title.upper().split()]
    words = [w for w in words if w and w not in _TITLE_FILLER]
    # "MASONRY WALL REINFORCING SCHEDULE" schedules walls.
    if len(words) > 1 and words[-1] in ("REINFORCING", "REINFORCEMENT", "REINF"):
        words.pop()
    if not words:
        return False
    if len(family) == 1:
        # One letter is the initial of too many words: "CLASS B TENSION SPLICE
        # SCHEDULE" named the C family through CLASS, and UT Law's columns
        # C-12 were reported missing from a lap-splice table. A one-letter
        # family must be the schedule's HEAD NOUN, the word before SCHEDULE —
        # and a word, not an abbreviation: a CMU SCHEDULE is not a schedule of
        # C (column) marks.
        return words[-1][0] == family and len(words[-1]) >= 4
    if family == "EP" and any(w.startswith("EMBED") for w in words):
        return True  # "EMBED SCHEDULE": the PLATE of an embed plate goes unsaid (9361's EP1-1 .. EP13-1)
    initials = "".join(w[0] for w in words)
    if family in initials:
        return True
    for word in words:
        if word[0] != family[0]:
            continue
        rest = iter(word[1:])
        if all(ch in rest for ch in family[1:]):
            return True
    return False


_FAULT_POINT = re.compile(r"(?m)^[ \t]*X ([A-Z]{1,2})\d{1,2}[ \t]*$")
# "W6 STAIR COLUMN" is a steel section, not wall mark W6 (Navy tower S-435).
_STEEL_AFTER = re.compile(r"\s+(?:[A-Z]+\s+){0,2}(?:COLUMNS?|BEAMS?|POSTS?|GIRDERS?)\b")
_EXISTING_AFTER = re.compile(r"\s*\((?:E|EX|EXIST(?:ING)?)\)|\s+EXISTING\b")
_EXISTING_BEFORE = re.compile(r"(?:\((?:E|EX|EXIST(?:ING)?)\)|\bEXISTING)[ \t]*\Z")


_MARK_RANGE = re.compile(r"\b([A-Z]{1,4})(-?)(\d{1,3})\s*(?:THRU|THROUGH|TO)\s*([A-Z]{1,4})-?(\d{1,3})\b")
MAX_RANGE = 30


def _mark_schedules(pages: list[Page], chunks: list[Chunk]):
    """The mark schedules in the text: a heading naming a family (PILE CAP SCHEDULE for
    PC) over at least MIN_SCHEDULE_MARKS of its marks. Shared by the two schedule checks."""
    sheet_keys = {normalize(p.sheet_number) for p in pages if p.sheet_number}
    sheet_numbers = {p.sheet_number.upper() for p in pages if p.sheet_number}
    # None: on every sheet
    callout_ids: dict[str | None, set[str]] = {None: detail_ids(c.text for c in chunks) | length_symbols(c.text for c in chunks)}
    discipline_of = {p.id: p.discipline for p in pages}
    # ...and beside one of THIS set's sheet numbers when they carry no dot: Ops writes
    # detail E4 of A503 as "E4" over "A503", which read as equipment E4 missing from a schedule.
    undotted = sorted((n for n in sheet_numbers if "." not in n), key=len, reverse=True)
    if undotted:
        # A second callout may sit between ("E3 C1 A503": two callouts over one sheet number).
        beside = re.compile(rf"(?<![\w./-])([A-Z]\d{{1,2}})(?=(?:\s+[A-Z]\d{{1,2}})?\s*/?\s*"
                            rf"(?:{'|'.join(map(re.escape, undotted))})(?![\w.]))")
        # Kept per discipline: a window tag W3 beside "A-511" on the architect's plan says nothing
        # about the masonry wall W3 on the engineer's (Navy tower).
        for c in chunks:
            for m in beside.finditer(c.text.upper()):
                callout_ids.setdefault(discipline_of.get(c.page_id), set()).add(m.group(1))
    # On the plan side and the schedule side alike: a grade listed in a
    # schedule's notes is not one of its rows either.
    catalogue = catalogue_ids(c.text for c in chunks)

    def marks_of(chunk: Chunk) -> dict[str, set[str]]:
        families: dict[str, set[str]] = {}
        for ident in chunk.identifiers:
            if ident in sheet_keys or ident in catalogue:
                continue
            parts = _mark_parts(ident)
            if parts is None:
                continue
            families.setdefault(parts[0], set()).add(ident)
        return families

    # A family's schedule PAGES, not just its schedule chunks. A schedule is
    # routinely split across two chunks and only one carries the word
    # SCHEDULE; counting the whole page as "the schedule" means a mark in the
    # continuation is still found. The cost is a check that is blind on a plan
    # sheet which carries its own schedule — a missed finding, which is the
    # direction an error here is allowed to fall.
    # (family, heading chunk, title, the chunks of its rows, whether it stands alone as a schedule)
    entries: list[tuple[str, Chunk, str, list[Chunk], bool]] = []
    on_page: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        on_page.setdefault(chunk.page_id, []).append(chunk)
    # The drawing index lists sheet TITLES — "A1.26 STOREFRONT SCHEDULE",
    # "UNIT PLAN & ELEV. - S1-S2A" — so read as a schedule it made UT Law's
    # unit types S2A, S4A, S4B "storefront marks", and S1A on the floor plans
    # a storefront missing from its schedule. It is neither schedule nor plan.
    # Only its ENTRIES are dropped: a cover sheet may carry a real schedule
    # beside its index, and that heading still counts.
    indexes = index_page_ids(chunks)
    for chunk in chunks:
        if not _SCHEDULE_WORD.search(chunk.text):
            continue
        titles = schedule_titles(without_index_entries(chunk.text) if chunk.page_id in indexes else chunk.text)
        if not titles:
            continue
        # The heading's own chunk, plus the rows printed under it when the
        # table is a separate text block.
        body = [chunk] + [
            c for c in on_page.get(chunk.page_id, []) if c is not chunk and _under_heading(chunk.bbox, c.bbox)
        ]
        families: dict[str, set[str]] = {}
        for c in body:
            for family, marks in marks_of(c).items():
                families.setdefault(family, set()).update(marks)
        has_mark_column = any(_MARK_COLUMN.search(c.text.upper()) for c in body)
        for family, marks in families.items():
            # The schedule must be a heading, and a heading about THIS family.
            named = [t for t in titles if title_names_family(t, family)]
            if not named:
                continue
            # One listed mark is a schedule only as a row under a MARK column, and only for a
            # family of two or more letters: 9361's masonry wall schedule lists MW-1 alone, and
            # MW-2 on five framing plans had no row (bidder Q 02.27).
            alone = len(marks) >= MIN_SCHEDULE_MARKS or (has_mark_column and len(family) >= 2)
            entries.append((family, chunk, named[0], body, alone))
    return entries, marks_of, indexes, sheet_keys, sheet_numbers, callout_ids


def _merge_schedules(entries):
    """The schedules of each family as one: its pages, first heading, name, whether marks carry a
    dot, the text and the chunks of its rows."""
    schedule_pages: dict[str, set[str]] = {}
    schedule_chunk: dict[str, Chunk] = {}
    schedule_name: dict[str, str] = {}
    dotted: dict[str, bool] = {}
    schedule_text: dict[str, list[str]] = {}
    schedule_body: dict[str, set[str]] = {}
    for family, chunk, name, body, alone in entries:
        if not alone:
            continue
        schedule_pages.setdefault(family, set()).add(chunk.page_id)
        schedule_chunk.setdefault(family, chunk)
        schedule_name.setdefault(family, name)
        dotted[family] = dotted.get(family, False) or any(_writes_dotted(family, c.text) for c in body)
        schedule_text.setdefault(family, []).extend(c.text.upper() for c in body)
        schedule_body.setdefault(family, set()).update(c.id for c in body)
    # A schedule too short to stand alone still lists its row: the Navy tower set has one louver
    # schedule per building, and L5 is the only row of A-612's.
    for family, chunk, _, _, alone in entries:
        if not alone and family in schedule_pages:
            schedule_pages[family].add(chunk.page_id)
    return schedule_pages, schedule_chunk, schedule_name, dotted, schedule_text, schedule_body


def _by_kind(entries, by_page: dict[str, Page]) -> list[list]:
    """The entries in layers holding one KIND of schedule per family. W is a wall on the structural
    sheets and a window on the architect's (Navy tower), and read as one family the window
    schedule's W3 hid a masonry wall W3 its own schedule lacks. Two schedules are one kind when
    they are the same discipline's (or none was read) or their titles share a word."""
    kinds: dict[str, list[list]] = {}
    for entry in entries:
        family, chunk, name = entry[:3]
        own = by_page[chunk.page_id].discipline if chunk.page_id in by_page else None
        words = set(name.split()) - _TITLE_FILLER
        same = [k for k in kinds.setdefault(family, [])
                if any(own is None or d is None or d == own or words & w for d, w, _ in k)]
        merged = [x for k in same for x in k] + [(own, words, entry)]
        kinds[family] = [k for k in kinds[family] if k not in same] + [merged]
    layers: list[list] = []
    for groups in kinds.values():
        # By discipline name, never by read order: the layer is part of a finding's fingerprint.
        for i, group in enumerate(sorted(groups, key=lambda k: min(d or "" for d, _, _ in k))):
            if i == len(layers):
                layers.append([])
            layers[i].extend(e for _, _, e in group)
    return layers


def unscheduled_marks(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    notes: list[str] = []
    by_page = {p.id: p for p in pages}
    entries, marks_of, indexes, _, sheet_numbers, callout_ids = _mark_schedules(pages, chunks)
    if not any(e[4] for e in entries):
        notes.append(
            "Schedule check: no schedule found in this project's text (a heading "
            "naming a mark family, such as PILE CAP SCHEDULE for PC marks, with "
            "at least two of its marks), so no mark was checked."
        )
        return [], notes
    findings: list[Finding] = []
    for i, layer in enumerate(_by_kind(entries, by_page)):
        findings += _marks_without_row(layer, i, by_page, chunks, marks_of, indexes, sheet_numbers, callout_ids)
    return _cap("unscheduled_mark", findings, notes), notes


_TABLE_MARK_COLUMN = re.compile(r"(?m)^\|\s*(?:[A-Z]+ ){0,3}MARK\s*\|")
MIN_TAGS_BESIDE = 3


def _tagged_beside(family: str, marks: set[str], chunk: Chunk, table: Chunk | None, page_chunks: list[Chunk]) -> set[str]:
    """The marks this plan's own schedule leaves out: S-110 (Navy tower) tags masonry walls W3 over
    and over beside a schedule of W1 and W2. Only against a schedule read as one table, a mark that
    begins no table row on the sheet, and one printed MIN_TAGS_BESIDE times. Pure."""
    if table is None or chunk is table:
        return set()
    out = set()
    for mark in marks - set(table.identifiers):
        pattern = _mark_pattern(mark)
        texts = [c.text.upper() for c in page_chunks if not c.ocr]
        row = re.compile(r"(?m)^\|\s*" + pattern.pattern + r"\s*\|")
        if sum(len(pattern.findall(t)) for t in texts) >= MIN_TAGS_BESIDE and not any(row.search(t) for t in texts):
            out.add(mark)
    return out


def numbered_by_room(texts) -> bool:
    """A door schedule whose doors take their room's number, wing letter first (A101 .. E119): a bare
    D108 on a plan is then the corridor as much as its door (Jennie Dean). Pure."""
    numbers: dict[str, set[str]] = {}
    for text in texts:
        for letter, number in re.findall(r"(?<![\w./-])([A-Z])(\d{3})[A-Z]?(?![\w./-])", text):
            numbers.setdefault(letter, set()).add(number)
    return sum(len(n) >= 5 for n in numbers.values()) >= 3


def _marks_without_row(layer, index, by_page, chunks, marks_of, indexes, sheet_numbers, callout_ids) -> list[Finding]:
    """`unscheduled_marks` over one kind of schedule per family (`_by_kind`)."""
    schedule_pages, schedule_chunk, schedule_name, dotted, schedule_text, schedule_body = _merge_schedules(layer)
    # A schedule read as one table under a MARK column states its rows exactly.
    schedule_table = {(family, chunk.page_id): chunk for family, chunk, _, body, alone in layer
                      if alone and chunk.text.lstrip().startswith("|") and _TABLE_MARK_COLUMN.search(chunk.text.upper())}
    same_page: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        same_page.setdefault(chunk.page_id, []).append(chunk)
    scheduled: dict[str, set[str]] = {}
    on_plans: dict[str, dict[str, list[tuple[Page, Chunk]]]] = {}
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None:
            continue
        for family, marks in marks_of(chunk).items():
            if family not in schedule_pages:
                continue
            if chunk.page_id in schedule_pages[family]:
                # OCR-read schedule rows count: they can only SUPPRESS a finding.
                tagged = set() if chunk.ocr else _tagged_beside(family, marks, chunk, schedule_table.get((family, page.id)),
                                                                same_page[page.id])
                scheduled.setdefault(family, set()).update(marks - tagged)
                for mark in tagged:
                    on_plans.setdefault(family, {}).setdefault(mark, []).append((page, chunk))
            elif chunk.page_id in indexes:
                # An index lists sheet titles ("UNIT PLAN - S1-S2A"); a mark in
                # one is nobody's drawn element.
                continue
            elif chunk.ocr:
                # ...but a mark READ by OCR on a plan is never the finding: a
                # misread is a mark nobody drew.
                continue
            else:
                for mark in marks:
                    on_plans.setdefault(family, {}).setdefault(mark, []).append((page, chunk))

    # A row may list a RANGE: Warner Park M800's chiller schedule reads "CH-1 THRU
    # CH-4", which lists CH-2 and CH-3 too.
    for family, texts in schedule_text.items():
        for text in texts:
            for m in _MARK_RANGE.finditer(text):
                if m.group(1) != family or m.group(4) != family:
                    continue
                lo, hi = int(m.group(3)), int(m.group(5))
                if lo < hi <= lo + MAX_RANGE:
                    width = len(m.group(3)) if m.group(3).startswith("0") else 1
                    scheduled.setdefault(family, set()).update(f"{family}{k:0{width}d}" for k in range(lo, hi + 1))

    # A sheet that shows several marks of a family the schedule does not list,
    # and fewer that it does, is using those letters for something else: the
    # roof plan's R7..R18 beside a railing schedule of R1..R6, R-19 and R-30
    # insulation values, a code sheet's generic TA02..TA10 accessory diagrams.
    # A real gap is the exception on a sheet that otherwise speaks the
    # schedule's vocabulary — S2.01 tags two F6.0 among some thirty F5.0,
    # F7.0, F8.0 and F11.0 footings.
    foreign: set[tuple[str, str]] = set()
    # So is a sheet whose own table of something else lists them: the wind zones D1..D5 of a
    # "COMPONENTS AND CLADDING SCHEDULE" (Navy pier AS003) are no doors.
    for chunk in chunks:
        if chunk.text.lstrip().startswith("|") and (titles := schedule_titles(chunk.text)):
            for family, marks in marks_of(chunk).items():
                if len(marks) >= MIN_SCHEDULE_MARKS and not any(title_names_family(t, family) for t in titles):
                    foreign.add((family, chunk.page_id))
        # A fault point on a one-line diagram, "x F5" (Ray-Pec E202 beside light fixtures F1..F3).
        foreign |= {(m[1], chunk.page_id) for m in _FAULT_POINT.finditer(chunk.text.upper())}
    for family, marks in on_plans.items():
        in_schedule = scheduled.get(family, set())
        per_page: dict[str, tuple[set[str], set[str]]] = {}
        for mark, places in marks.items():
            for page, _ in places:
                listed, unlisted = per_page.setdefault(page.id, (set(), set()))
                (listed if mark in in_schedule else unlisted).add(mark)
        for page_id, (listed, unlisted) in per_page.items():
            if len(unlisted) >= 2 and len(unlisted) > len(listed):
                foreign.add((family, page_id))
    schedule_discipline = {
        family: by_page[schedule_chunk[family].page_id].discipline for family in schedule_chunk
    }

    findings: list[Finding] = []
    for family in sorted(on_plans):
        in_schedule = scheduled.get(family, set())
        # Only marks SHAPED like the schedule's own: a schedule of S1, S2 slab
        # marks says nothing about S501, which is a sheet number.
        shapes = {_mark_parts(m)[1:] for m in in_schedule}
        title = schedule_name.get(family) or f"{family} schedule"
        by_room = "DOOR" in title.upper() and numbered_by_room(
            c.text.upper() for c in chunks if c.page_id in schedule_pages[family])
        schedule_page = by_page[schedule_chunk[family].page_id]
        def shown(mark: str, texts: list[str]) -> str:
            """The mark as the drawings print it (F6.0), not as the index
            stores it (F60) — a reader searches the sheet for what we quote."""
            pattern = _mark_pattern(mark, dotted.get(family, False))
            for text in texts:
                hit = pattern.search(text)
                if hit:
                    return hit.group(0)
            return mark

        listed = [shown(m, schedule_text.get(family, [])) for m in sorted(in_schedule, key=lambda m: (len(m), m))]

        for mark, places in sorted(on_plans[family].items()):
            if mark in in_schedule or _mark_parts(mark)[1:] not in shapes or mark in callout_ids[None]:
                continue
            if by_room and re.fullmatch(r"[A-Z]\d{3}", mark):
                continue
            # C-15.E / C-15.S: the scheduled column C-15 with an eccentric step
            # or a slope within its height (UT Law's plan notes define both).
            if family == "C" and mark[-1] in "ES" and mark[:-1] in in_schedule:
                continue
            pattern = _mark_pattern(mark, dotted.get(family, False))
            # "P-8 (E)", "(E) SF4.3": existing work, which a schedule of new work never lists.
            if any(_EXISTING_AFTER.match(u, h.end()) or _EXISTING_BEFORE.search(u[max(0, h.start() - 12) : h.start()]) for u in (c.text.upper() for _, c in places)
                   for h in pattern.finditer(u)):
                continue
            evidence: list[dict] = []
            for page, chunk in places:
                if (family, page.id) in foreign or mark in callout_ids.get(page.discipline, ()):
                    continue
                # A schedule speaks for its own discipline's sheets: a footing
                # schedule says nothing about F10 on an architectural sheet.
                own = schedule_discipline.get(family)
                if own and page.discipline and page.discipline != own:
                    continue
                upper = chunk.text.upper()
                hit = next(
                    (h for h in pattern.finditer(upper)
                     if not _FASTENER_AFTER.match(upper[h.end() : h.end() + 60])
                     and not in_listing(upper, h.start(), h.end())
                     and not part_of_other_label(upper, h.start(), h.end())
                     and not referenced(upper, h.start())
                     and not legend_sample(upper, h.start(), h.end())
                     # "P26-48L-500-WW-G2-AR-T3-UNV-DD": one field of a catalogue number (8595 EL002).
                     and not (upper[: h.start()].endswith("-") and upper.startswith("-", h.end()))
                     and not (family == "W" and _STEEL_AFTER.match(upper, h.end()))
                     # "WIND LOADS ON S0.0": the start of sheet S0.01, cut off.
                     and not ("." in h.group(0) and any(s.startswith(h.group(0)) for s in sheet_numbers))
                     # "FP3-1": sheet FP3-1 (Victaulic), not fire pump FP3.
                     and not any(len(s) > len(h.group(0)) and upper.startswith(s, h.start()) for s in sheet_numbers)),
                    None,
                )
                if hit is None:
                    # The identifier index saw it and the raw text does not
                    # show it plainly — or shows it only as a product type
                    # ("TYPE S-8 … SCREWS"); no quote means nothing to check.
                    continue
                if len(evidence) < MAX_EVIDENCE:
                    term = chunk.text[hit.start():hit.end()]
                    quote = _quote(chunk.text, hit.start(), hit.end())
                    # A plan whose linework was read as a table quotes as empty cells.
                    evidence.append(_evidence(page, chunk, term if "| | |" in quote else quote, term=term))
            if not evidence:
                continue
            printed = shown(mark, [c.text.upper() for _, c in places])
            distinct_places = {(e["documentId"], e["pageNumber"], e["chunkId"]) for e in evidence}
            # The sheet's own schedule when it carries one (a set may have one per building).
            beside = next((c for (f, pid), c in schedule_table.items()
                           if f == family and by_page[pid].document_id == evidence[0]["documentId"]
                           and by_page[pid].page_number == evidence[0]["pageNumber"]), None)
            evidence.append(
                _evidence(
                    by_page[beside.page_id] if beside else schedule_page,
                    beside or schedule_chunk[family],
                    f"{title}: lists {', '.join(listed[:12])}{'…' if len(listed) > 12 else ''}",
                    role="context",
                    term=title,
                )
            )
            # Called out in two places is a mark someone drew on purpose; once
            # could be a stray note that happens to share the shape.
            confidence = "high" if len(distinct_places) >= 2 else "medium"
            where = _where(evidence)
            findings.append(
                Finding(
                    check_type="unscheduled_mark",
                    fingerprint=fingerprint("unscheduled_mark", mark, *([title] if index else [])),
                    confidence=confidence,
                    subject=f"{printed} has no entry in the {title.lower()}",
                    question=(
                        f"Mark {printed} is shown on {where}, but the {title} lists "
                        f"{', '.join(listed[:12])} and has no entry for {printed}. Please "
                        f"provide the {title} entry for {printed}, or confirm which mark "
                        "is intended."
                    ),
                    evidence=evidence,
                    facts={
                        "mark": printed,
                        "schedule": title,
                        "scheduledMarks": listed[:12],
                        "shownOn": where,
                    },
                )
            )
    return findings


def schedules_never_used(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    """A schedule whose marks no other text prints: which element gets which row is
    shown nowhere. 9358 S0.02 schedules base plates BP1-BP5 and defines a "BP(##)
    base plate call-out", and no plan or detail calls one out.

    An absence, so only where the reading is trusted: another family scheduled by
    the same discipline must be called out elsewhere (the plans' tags are readable text), and
    any copy of a mark (OCR'd, "BP-2", "BP(2)") outside the schedule counts as a use."""
    entries, marks_of, indexes, *_rest = _mark_schedules(pages, chunks)
    schedule_pages, schedule_chunk, schedule_name, _, schedule_text, schedule_body = _merge_schedules(entries)
    by_page = {p.id: p for p in pages}
    use = {f: re.compile(rf"(?<![A-Z0-9.]){re.escape(f)}\s*-?\s*\(?\s*\d") for f in schedule_pages}

    def speaks_for(family: str, chunk: Chunk) -> bool:
        # A schedule speaks for its own discipline's sheets: "BP 1" on a landscape plan is not a base plate.
        own = by_page[schedule_chunk[family].page_id].discipline
        # A general sheet's speaks for the whole set (Madison 9289 GM2's heaters, tagged on M101).
        other = by_page[chunk.page_id].discipline if chunk.page_id in by_page else None
        return not (own and other and other != own and own != "general")

    used = {f for f in schedule_pages
            if any(c.id not in schedule_body[f] and c.page_id not in indexes and speaks_for(f, c)
                   and use[f].search(c.text.upper()) for c in chunks)}
    findings: list[Finding] = []
    for family in sorted(set(schedule_pages) - used):
        chunk = schedule_chunk[family]
        # Not only on the same sheet: 9361 S3003-1's thickened slab schedule (TS20) stands alone there.
        own = by_page[chunk.page_id].discipline
        if not any(chunk.page_id in schedule_pages[f] or (own and by_page[schedule_chunk[f].page_id].discipline == own)
                   for f in used):
            continue
        # 7952's strip footings SF2-SF6: the foundation plan that tags them was not in the PDF.
        if own and set_incomplete(pages, chunks, own):
            continue
        listed = sorted({m for c in chunks if c.id in schedule_body[family] for m in marks_of(c).get(family, ())},
                        key=lambda m: (len(m), m))
        title = schedule_name[family]
        page = by_page[chunk.page_id]
        sheet = page_label(page)
        shown = ", ".join(listed[:12]) + ("…" if len(listed) > 12 else "")
        findings.append(Finding(
            check_type="schedule_not_used",
            fingerprint=fingerprint("schedule_not_used", family),
            confidence="medium",
            subject=f"{title.title()} on {sheet} lists {shown}, but no drawing calls {'them' if len(listed) > 1 else 'it'} out",
            question=(f"The {title} on {sheet} lists {shown}, but no plan or detail calls "
                      f"{'out any of them' if len(listed) > 1 else 'it out'}, so the drawings do not show which element gets which. Please show the {family} marks "
                      "on the plans, or state where each one applies."),
            evidence=[_evidence(page, chunk, f"{title}: lists {shown}", term=title)],
            facts={"family": family, "schedule": title, "scheduledMarks": listed[:12], "sheet": sheet},
        ))
    return findings, []


# --- Check 3: notes the drafter left open --------------------------------------

# (pattern, confidence, what it means). HIGH is text that says outright the
# information does not exist yet. LOW is a verification instruction: often a
# genuine gap, often boilerplate telling the contractor to check dimensions,
# so it is proposed but not pre-selected.
_NO_REFERENCE = "reference never filled in"
_VARIES = "different values, none printed"
_OPEN_ITEM_PATTERNS: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"(?<![A-Z0-9.])T\.?B\.?D\.?(?![A-Z0-9]|\.[A-Z0-9])"), "high", "to be determined"),
    # \s: Sioux Falls SB101's canopy mat, "SIZE & REINF TO" over "BE CONFIRMED ONCE FINAL".
    (re.compile(r"\bTO\s+BE\s+DETERMINED\b"), "high", "to be determined"),
    (re.compile(r"\bTO\s+BE\s+CONFIRMED\b"), "high", "to be confirmed"),
    (re.compile(r"\bNOT YET (?:DETERMINED|DESIGNED|SELECTED|CONFIRMED|AVAILABLE)\b"), "high", "not yet determined"),
    (re.compile(r"\bINFORMATION (?:TO FOLLOW|PENDING|NOT AVAILABLE)\b"), "high", "information to follow"),
    # Never part of a longer dotted abbreviation: C-301's "TRAFFIC BEARING
    # (T.B.C.O.)" is a cover rating, and was proposed as an open item.
    (re.compile(r"(?<![A-Z0-9.])T\.?B\.?C\.?(?![A-Z0-9]|\.[A-Z0-9])"), "medium", "to be confirmed"),
    (re.compile(r"\?{2,}"), "medium", "unresolved"),
    (re.compile(r"\bPENDING (?:APPROVAL|CONFIRMATION|DESIGN|REVIEW|INFORMATION)\b"), "medium", "pending"),
    # A length left as X's: EP9-1's anchor "BAR x XX\"" (9361 S4001-1), "MAXIMUM OF X'-XX\" OC"; never X's in
    # quote marks, which a note is defining ('JOISTS MARKED "XXKSP" (DEPTH = "XX" AS SHOWN ON PLAN)', VA Salem S001)
    # (9502 S800). Two X's in the inches at least: a legend's sample symbol is X'-X" (Ops S100, A001).
    (re.compile(r"(?<![A-Z0-9'\"-])(?:X{1,3}'\s*-\s*)?XX+\"(?![A-Z0-9])"), "medium", "placeholder never filled in"),
    # A pointer whose sheet was never typed in: "SEE X/SXXX FOR JOINT INFORMATION" (9358 S1.1A),
    # "SEE __/S___" (S0.02), "CAP PLATE. SEE ______" (S8.10). Only after a pointer word: a legend's
    # sample symbol prints X/SXXX alone. A pointer that names the sheet ("REFER TO X/S3000-1", 9361
    # S2000-1, whose seven details have one on column footings) is answered by looking there.
    (re.compile(r"\b(?:SEE|REFER(?:ENCE)?\s+TO|PER)\s+(?:DETAILS?\s+|SHEETS?\s+)?"
                r"(?:(?:X{1,3}|_+|#{1,3}|\d{1,3})\s*/\s*[A-Z]{1,3}[-. ]?(?:X{2,}|_{2,}|#+)|_{3,})"),
     "medium", _NO_REFERENCE),
    # "REFER TO DETAIL XXXX FOR ADDITIONAL INFORMATION" (Lake Myra S1.1): the word says a detail, the X's no number.
    (re.compile(r"\b(?:SEE|REFER(?:ENCE)?\s+TO|PER)\s+(?:DETAIL|SECTION|SHEET)\s+X{2,4}(?![\w/.-])"), "medium", _NO_REFERENCE),
    # Revit prints this where the tagged elements hold different values: "TSE = <varies>" on a
    # slab, a footing schedule's size (Madison 9289 02 S101, 01 S101). Structural sheets only:
    # an electrical schedule groups its circuits this way on purpose (9610 E602).
    (re.compile(r"<\s*VARIES\s*>"), "medium", _VARIES),
]
# "VERIFY IN FIELD" is not on this list on purpose. It is an instruction to the
# contractor — take the measurement on site — and the contract makes that the
# contractor's job; an RFI is for what the documents cannot answer.
# A note handing the open item to another party is that party's work, settled
# through a submittal or shop drawing, not a question to the designer:
# "CONNECTION TO BE DETERMINED BY FABRICATOR", "DIMENSIONS TO BE CONFIRMED BY
# CONTRACTOR".
_OTHER_PARTY = re.compile(
    r"\b(?:CONTRACTOR|SUB-?CONTRACTOR|G\.?C\.?|FABRICATOR|SUPPLIER|MANUFACTURER|VENDOR|INSTALLER|"
    r"SUBMITTALS?|SHOP\s+DRAWINGS?|DELEGATED|BY\s+OTHERS|IN\s+(?:THE\s+)?FIELD|ON\s+(?:THE\s+)?(?:JOB\s*)?SITE|"
    # Victaulic E0.1: "TO BE DETERMINED BY OWNER", "TBD … PROVIDE A $2,500 ALLOWANCE".
    r"OWNER|ALLOWANCES?|"
    # UT Law A1.02: "TO BE CONFIRMED AT LATER DATE BY FIELD TESTING IF FULL
    # ERRC SYSTEM IS REQUIRED" — settled by a test on site, not by a designer.
    # VA Lexington S005: "SPACING OF DIAGONALS TO BE DETERMINED BY TRUSS DESIGNER".
    # 8027 S002: "AGGREGATE PIER (AP) SIZE, QUANTITY, SPACING, AND DEPTH TO BE DETERMINED BY AP DESIGNER".
    r"(?:TRUSS|PIERS?|AP|PILES?|HP|JOIST|STAIR|PRECAST|SHORING|SPRINKLER)\s+DESIGNER|"
    # A chamber maker's standard sheets: "MANIFOLD SIZE TO BE DETERMINED BY SITE DESIGN ENGINEER" beside the layout that
    # gives it, 15" (Sioux Falls CJ106).
    r"SITE\s+DESIGN\s+ENGINEER|"
    # State Center S001: "ARE TO BE DETERMINED DURING SPECIAL INSPECTIONS".
    r"FIELD\s+TEST(?:S|ING)?|DURING\s+(?:SPECIAL\s+)?INSPECTIONS?)\b"
)
# The note carries on under the marker: "TO BE DETERMINED BY" over "ARCHITECT IN THE FIELD",
# "TO BE DETERMINED" over "WITH ARCHITECT/OWNER THROUGH SHOP DRAWING" (Madison 7662).
_CARRIES_ON = re.compile(r"^[ \t]*(?:(?:BY|WITH)[ \t]*\n|\n[ \t]*(?=(?:BY|WITH|THROUGH|DURING)\b))([^.\n]+)")
# A panel's terminals, "TBL AND TBC" (Rockford E111).
_TERMINALS = re.compile(r"\bTB[A-Z]\s*(?:AND|&|,|/)\s*$")
# TBD is also a model: Titus's plenum slot diffuser, beside its return, the TBR.
_TITUS = re.compile(r"\bTITUS[\s|]+$")
# An abbreviation legend's row ("TBD = TO BE DETERMINED") defines the marker; it
# is not an open item.
_ABBREV_DEFINITION = re.compile(
    r"^\s*T\.?B\.?[DC]\.?\s*(?:=|:|-|–|—|\s{2,})\s*TO\s+BE\s+(?:DETERMINED|CONFIRMED)\.?\s*$", re.I
)
# A marker followed by the rule that decides it is not open: UT Law A1.09
# reprints UL text, "Width to be determined on the basis of protection
# thickness and column size".
_RULE_GIVEN = re.compile(
    r"^\W{0,3}(?:ON\s+THE\s+BASIS\s+OF|BASED\s+(?:ON|UPON)|ACCORDING\s+TO|IN\s+ACCORDANCE\s+WITH|"
    # "FACTORS TO BE DETERMINED AT THE GREATER OF 2x DESIGN STORY DRIFT AND 2%" (VA San Diego SJ531)
    r"(?:AT|AS|FROM)\s+THE\s+(?:GREATER|LESSER|LARGER|SMALLER)\s+OF|"
    # "FINAL … SPECIES SELECTION IS TO BE DETERMINED AT SITE PLAN SUBMISSION" (Jennie Dean L1.01)
    r"(?:AT|WITH|DURING|UPON)\s+(?:[A-Z]+\s+){0,3}(?:SUBMISSION|SUBMITTAL)\b|"
    # A step the installer takes before the work: "TO BE CONFIRMED WITH THE ARCHITECT PRIOR TO ROUGH-IN" (Cooper ISD T001)
    r"WITH\b[^.]{0,80}?\bPRIOR\s+TO)\b"
)
# "DETERMINED BY <what decides it>": Bartillon's Halton sheet, "VFD PHYSICAL DIMENSIONS TO BE
# DETERMINED BY" over "MOTOR HORSEPOWER AND VOLTAGE." A BY at a line's end carries on onto the
# next line, and may itself start one (Solon L101: "BY GRADING AND CONSTRUCTION ACTIVITIES").
# Still open when the BY names whoever designs it ("BY ARCHITECT", "BY STRUCTURAL");
# another party (contractor, owner…) is `_OTHER_PARTY`'s.
_DECIDED_BY = re.compile(r"^[ \t]*(?:\n[ \t]*)?BY(?:[ \t]+([^.\n]+)|[ \t]*\n[ \t]*([^.\n]+))")
# the geotechnical engineer decides from the soil found on site (Madison 9289 S301).
_DESIGNER = re.compile(
    r"\b(?<!GEOTECH )(?<!GEOTECHNICAL )(?:ARCHITECTS?|ENGINEERS?|E\.?O\.?R|DESIGNERS?|CONSULTANTS?|A/?E|STRUCTURAL|ARCHITECTURAL|"
    r"MECHANICAL|ELECTRICAL|PLUMBING|CIVIL|DESIGN)\b"
)


def _rule_follows(after: str) -> bool:
    """True when the words right after an open-item marker state what decides it. Pure."""
    if _RULE_GIVEN.match(after):
        return True
    m = _DECIDED_BY.match(after)
    return bool(m) and not _DESIGNER.search(m.group(1) or m.group(2))
# A colour left open is picked by the architect from submitted samples
# ("COLOR TBD" on Denver's materials legends and signage, nine of them).
# 8027 E300: "FINAL FIXTURE COLOR SELECTIONS TO BE CONFIRMED WITH ARCHITECT".
# Ray-Pec A701's mosaic: "33% SPLIT BETWEEN THREE GRAYS, TBD BY ARCHITECT".
_COLOR_BEFORE = re.compile(r"\bCOLOU?RS?(?:\s+(?:SELECTIONS?|CHOICES?|SAMPLES?))?\s*[:=-]?\s*$|\b(?:GR[AE]Y|WHITE|BLACK|BEIGE|BRONZE)S?,\s*$")
# So is a light fixture's ("TYPE 4 DISTRIBUTION, TBD FINISH, INTEGRAL MOTION SENSOR", VIEW Academy E002).
_FINISH_AFTER = re.compile(r"\s+FINISH\s*(?:[,.;]|$)")
# The names on the sign at the site gate ("CIVIL ENGINEER: TO BE DETERMINED", Ray-Pec G201).
_SITE_SIGN = re.compile(r"\b(?:JOB\s?SITE|PROJECT|CONSTRUCTION)\s+SIGN\b")
# "TELECOMMUNICATIONS BONDING CONDUCTOR (TBC)": the letters are a name the
# set defines, and every TBC in it means that conductor (Bartillon E-sheets).
_DEFINED = re.compile(r"((?:[A-Z]+\s+){2,5})\((T\.?B\.?[CD]\.?)\)")
_RANK = {"high": 0, "medium": 1, "low": 2}
# An abbreviation list prints the letters and their meaning on two lines
# (Parks A001: "TBD" over "TO BE DETERMINED"); both halves are the definition.
_ABBREV_PAIR = re.compile(r"(?m)^[ \t]*T\.?B\.?[DC]\.?[ \t]*\n[ \t]*(?:=[ \t]*)?TO\s+BE\s+(?:DETERMINED|CONFIRMED)\.?[ \t]*$")


_TBD_LINE = re.compile(r"(?mi)^[ \t]*T\.?B\.?[DC]\.?[ \t]*$")
_TBD_MEANT = re.compile(r"(?mi)^[ \t]*TO\s+BE\s+(?:DETERMINED|CONFIRMED)\.?[ \t]*$")


def defined_acronyms(texts) -> set[str]:
    """TBC/TBD written in brackets after words whose initials spell it. Pure."""
    out: set[str] = set()
    for text in texts:
        for m in _DEFINED.finditer(_upper(text)):
            letters = m.group(2).replace(".", "")
            if "".join(w[0] for w in m.group(1).split()[-3:]) == letters:
                out.add(letters)
    return out


# "B/ FTG ELEV. NOTED THUS [±XX'-XX\"]", "[ x'-xx\" ] INDICATES BOTTOM OF FOOTING" (River Bend S1.1),
# "SUBSCRIPT (XX\")" (8981 A-002): the X's stand for a value the plan prints.
# "OFFSET COLUMNS ARE DESIGNATED AS B(-X'-X\")-5(X'-XX\")" (7952's column schedules).
_SAMPLE_BEFORE = re.compile(r"\b(?:THUS|SUBSCRIPT|SUFFIX|SYMBOL)\W*$|\bDESIGNATED AS\b[^\n]{0,24}$")
# Revit's unfilled bar text, printed for a column another contract builds ("#X@XX\"" over "24\" DIA. / N.I.C.", 7952).
_BLANK_BARS = re.compile(r"#X\s*@\s*$")
_NOT_IN_CONTRACT = re.compile(r"\bN\.\s?I\.\s?C\b|\bNOT IN CONTRACT\b")
_SAMPLE_AFTER = re.compile(r"\W*\b(?:INDICATES?|DENOTES?|REPRESENTS?)\b")
_LEGEND_HEADING = re.compile(r"(?m)^[^\n]{0,40}\b(?:LEGEND|SYMBOLS)\b[ \t]*:?[ \t]*$")


def legend_symbol(upper: str, start: int, end: int) -> bool:
    """Whether a length left as X's is a legend's sample: a line holding only an abbreviation and
    the X's, with the abbreviation spelled out beside it ("TOF XX'-XX\"" over "TOP OF FOOTING
    ELEVATION FROM"; the Navy sets' plan legends). On a plan nothing spells it out. Pure."""
    a, b = upper.rfind("\n", 0, start) + 1, upper.find("\n", end)
    line = upper[a : b if b != -1 else len(upper)]
    if upper[start:end].endswith('XX"') and (
        _SAMPLE_BEFORE.search(upper[max(0, start - 40) : start]) or _SAMPLE_AFTER.match(upper[end : end + 20])
    ):
        return True
    # The sample alone on its line beside the legend's own "=" ("(+XX'-XX\")" over "=" over its meaning, Jennie Dean S-100)
    if re.fullmatch(r"[\s(<\[+-]*X+'\s*-\s*X+\"[\s)>\]]*", line) and re.match(r"\s*=\s*\n", upper[end:].lstrip(")>] ")):
        return True
    # or "T/F=XXX'-XX\"" beside "INDICATES TOP OF FOOTING ELEVATION" (VA Lexington S100)
    m = re.fullmatch(r"\s*([A-Z]{2,4}|[A-Z]/[A-Z])\s*=?\s*X{1,3}'\s*-\s*XX+\"\s*", line)
    return bool(m) and bool(re.search(
        r"\b" + r"\s+(?:OF\s+)?".join(f"{ch}[A-Z]+" for ch in m.group(1).replace("/", "")) + r"\b", upper))


def open_items(text: str) -> list[tuple[int, int, str, str]]:
    """Every (start, end, confidence, meaning) open-item marker in the text.

    Two patterns matching at the same spot report once, at the stronger
    confidence. No two patterns in today's list overlap, so this guards the
    list as it GROWS: a new pattern that happens to cover an old one must not
    double a finding, nor quietly demote it.
    """
    upper = _upper(text)
    hits: dict[int, tuple[int, int, str, str]] = {}
    for pattern, confidence, meaning in _OPEN_ITEM_PATTERNS:
        for m in pattern.finditer(upper):
            prev = hits.get(m.start())
            if prev is None or _RANK[confidence] < _RANK[prev[2]]:
                hits[m.start()] = (m.start(), m.end(), confidence, meaning)
    return sorted(hits.values())


def open_item_notes(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    # Keyed on the NOTE, not the page: the same "BEAM SIZE TBD" in the general
    # notes of forty sheets is one open item seen forty times.
    grouped: dict[str, dict] = {}
    handed_off = 0
    ruled = 0
    acronyms = defined_acronyms(c.text for c in chunks)
    # Letters in one column, meanings in another (8595 G001): both lines alone on one sheet are its glossary.
    glossaries = {c.page_id for c in chunks if _TBD_LINE.search(c.text)} & {
        c.page_id for c in chunks if _TBD_MEANT.search(c.text)}
    legends = {c.page_id for c in chunks if _LEGEND_HEADING.search(_upper(c.text))}
    nic = {c.page_id for c in chunks if _NOT_IN_CONTRACT.search(_upper(c.text))}
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None:
            continue
        upper = _upper(chunk.text)
        defined = [m.span() for m in _ABBREV_PAIR.finditer(upper)]
        for start, end, confidence, meaning in open_items(chunk.text):
            if upper[start:end].replace(".", "") in acronyms:
                continue
            if meaning == _VARIES and page.discipline != "structural":
                continue
            if any(a <= start and end <= b for a, b in defined) or legend_symbol(upper, start, end):
                continue
            if chunk.page_id in nic and _BLANK_BARS.search(upper[max(0, start - 6) : start]):
                continue
            if _TITUS.search(upper[max(0, start - 30) : start]) or _TERMINALS.search(upper[max(0, start - 12) : start]):
                continue
            if _COLOR_BEFORE.search(upper[max(0, start - 30) : start]):
                handed_off += 1
                continue
            if _FINISH_AFTER.match(upper, end):
                handed_off += 1
                continue
            carried = _CARRIES_ON.match(upper[end:])
            if _OTHER_PARTY.search(_sentence(upper, start, end) + " " + (carried.group(1) if carried else "")):
                handed_off += 1
                continue
            # "IF WIRED DIFFERENTLY THAN WHAT IS SHOWN, … REQUIREMENTS NEED TO BE CONFIRMED" (9610 E503): nothing is open as drawn.
            if _rule_follows(upper[end : end + 80]) or re.match(r"[\W\d]*IF\b", _sentence(upper, start, end)):
                ruled += 1
                continue
            quote = _quote(chunk.text, start, end)
            if _ABBREV_DEFINITION.match(quote):
                continue
            key = normalize(quote)
            if not key:
                continue
            # A line that is ONLY the marker is a table cell ("TBD" under
            # ACHIEVED BY on G2.01, eight rows of it). Alone it says nothing,
            # and every bare "TBD" in the project would group as one finding,
            # so it is named — and grouped — by the table it sits in.
            bare = key == normalize(chunk.text[start:end])
            if bare and chunk.page_id in glossaries:
                continue
            if bare and _SITE_SIGN.search(upper):
                handed_off += 1
                continue
            # Inches alone on a sheet with a legend are its sample (8981's life
            # safety plans: XX" over XX", required and provided egress width; Ray-Pec M000: XX" x XX").
            if re.fullmatch(r'X+"', upper[start:end]) and not re.search(r"[A-WYZ0-9]", quote.upper()) and chunk.page_id in legends:
                continue
            if bare and meaning == _NO_REFERENCE:
                # 9361 L1.1 prints "SEE X/CXXX" on the line under what it is about.
                above = chunk.text[:start].rstrip().rpartition("\n")[2].strip()
                quote = f"{above} {quote}".strip()
                key, bare = normalize(quote), False
            if bare and meaning == _VARIES:  # a schedule's cell: name the schedule it is under
                heads = [ln.strip() for ln in chunk.text[:start].split("\n") if _TABLE_WORD.search(ln.upper())]
                if heads:
                    quote = f"{heads[-1]}: {quote}"
                    key, bare = normalize(quote), False
            table = _table_title(chunk.text) if bare else None
            if table:
                key = f"{key}|{normalize(table)}"
            entry = grouped.setdefault(
                key, {"quote": quote, "table": table, "cells": 0, "confidence": confidence,
                      "meaning": meaning, "evidence": []}
            )
            if table:
                entry["cells"] += 1
            if _RANK[confidence] < _RANK[entry["confidence"]]:
                entry["confidence"], entry["meaning"] = confidence, meaning
            already = {(e["documentId"], e["pageNumber"]) for e in entry["evidence"]}
            if (page.document_id, page.page_number) not in already and len(entry["evidence"]) < MAX_EVIDENCE:
                entry["evidence"].append(_evidence(page, chunk, quote, term=chunk.text[start:end]))

    findings: list[Finding] = []
    for key, entry in sorted(grouped.items(), key=lambda kv: (_RANK[kv[1]["confidence"]], kv[0])):
        quote, where = entry["quote"], _where(entry["evidence"])
        short = quote if len(quote) <= 60 else quote[:57] + "…"
        if entry["meaning"] == _NO_REFERENCE and len(quote) > 60:
            at = open_items(quote)[0][0]  # the pointer itself, not the words before it
            short = "…" + quote[at : at + 57] if at else short
        ask = "Please provide the missing information, or confirm when it will be issued."
        if entry["meaning"] == _NO_REFERENCE:
            ask = "The detail or sheet it points to was never filled in. Please give the reference, or provide the detail."
        if entry["meaning"] == _VARIES:
            ask = "It prints in place of a value, so none is given. Please give the value for each element it covers."
        facts = {"note": quote, "meaning": entry["meaning"], "shownOn": where}
        if entry["table"]:
            table, cells = entry["table"], entry["cells"]
            many = f" ({cells} entries)" if cells > 1 else ""
            subject = f"Open item on {where}: \"{quote}\" in {table[:60]}{many}"
            question = (
                f"The table \"{table}\" on {where} has {cells if cells > 1 else 'an'} "
                f"entr{'ies' if cells > 1 else 'y'} reading only \"{quote}\". {ask}"
            )
            facts.update({"table": table, "entries": cells})
        else:
            subject = f"Open item on {where}: \"{short}\""
            question = f"The drawings note \"{quote}\" on {where}. {ask}"
        findings.append(
            Finding(
                check_type="open_item_note",
                fingerprint=fingerprint("open_item_note", key),
                confidence=entry["confidence"],
                subject=subject,
                question=question,
                evidence=entry["evidence"],
                facts=facts,
            )
        )
    notes: list[str] = []
    if handed_off:
        notes.append(
            f"Open-item check: {handed_off} open-item note(s) assign the item to the contractor, a supplier, "
            "a submittal or the owner (\"… BY CONTRACTOR\", \"BY OWNER\", an allowance, a colour chosen from samples); "
            "that is their decision, not a question for the designer, so none was proposed as an RFI."
        )
    if ruled:
        notes.append(
            f"Open-item check: {ruled} note(s) say how the value is decided (\"… to be determined on the "
            "basis of …\"), so none was proposed as an RFI."
        )
    return _cap("open_item_note", findings, notes), notes


TABLE_TITLE_LINES = 6  # a table's title is printed above its rows
_TABLE_WORD = re.compile(r"\b(?:SCHEDULES?|LEGENDS?|MATRIX|TABLES?)\b")
_COPYRIGHT = re.compile(r"COPYRIGHT|©|ALL RIGHTS RESERVED|UNAUTHORI[SZ]ED USE")


def _table_title(text: str) -> str | None:
    """The heading a chunk opens with: the first of its first few lines that
    reads as words (eight letters or more), with CAD letter-spacing
    ("F I R E   R E S I S T A N C E") closed up. None when there is none —
    the finding then keeps the bare marker rather than inventing a name.
    A line naming a table (SCHEDULE, LEGEND …) wins, and a copyright line never
    names one: Denver's materials legend opened with its title block's
    "@COPYRIGHT …" and its "ISSUANCE:" field."""
    lines = text.split("\n")[:TABLE_TITLE_LINES]
    named = [ln for ln in lines if _TABLE_WORD.search(ln.upper())]
    for line in named or lines:
        if _COPYRIGHT.search(line.upper()):
            continue
        line = line.strip()
        glyphs = line.split()
        if len(glyphs) >= 6 and sum(len(g) == 1 for g in glyphs) >= 0.8 * len(glyphs):
            # One glyph per "word": the real words are split by the wider gaps.
            line = " ".join(w.replace(" ", "") for w in re.split(r" {2,}", line))
        line = " ".join(line.split())
        if sum(c.isalpha() for c in line) >= 8 and not any(p.search(line.upper()) for p, *_ in _OPEN_ITEM_PATTERNS):
            return line
    return None


def _sentence(text: str, start: int, end: int) -> str:
    """The sentence (or note line) around a match: back to the previous full
    stop or line break, forward to the next."""
    # A dot between digits is a decimal ("$2,500.00"), not a full stop.
    stops = [m.start() for m in _STOP.finditer(text)]
    left = max([i for i in stops if i < start], default=-1)
    right = min([i for i in stops if i >= end], default=len(text))
    return text[left + 1 : right]


_STOP = re.compile(r"\n|\.(?!(?<=\d\.)\d)")


# --- Running them -------------------------------------------------------------


# --- Check 4: one tag, two ratings ---------------------------------------------

# An equipment tag: letters, a hyphen, a number (RTU-3, CF-2, EF-12, IRH-1).
# The hyphen is required: without it a tag is indistinguishable from a sheet
# number, a grid crossing or a mark, and a mark's value is a schedule question.
_TAG = re.compile(r"(?<![A-Z0-9.\-/])([A-Z]{1,4}-\d{1,3}[A-Z]?)(?![A-Z0-9]|-\d|\.\d|,\d)")
# A rating printed next to it, in a unit that rates EQUIPMENT. Dimensions,
# pipe sizes and elevations are not on the list: a 3/4" pipe to RTU-3 and a
# 1" pipe to RTU-3 are two pipes, not a conflict.
_RATING = re.compile(
    r"(?<![\d./-])(\d{1,2}[- ]\d/\d|\d/\d|\d{1,5}(?:\.\d{1,2})?)\s*"
    r"(MBH|BTUH|HP|CFM|GPM|KVA|KW|TONS?)(?![A-Z])"
)
_UNIT_NOUN = {
    "MBH": "input", "BTUH": "capacity", "HP": "motor horsepower", "CFM": "airflow",
    "GPM": "flow", "KW": "power", "KVA": "load", "TON": "capacity", "TONS": "capacity",
}
# How far after the tag its rating may be printed: one label is a tag and one
# or two lines under it ("UP TO\nRTU-3\n80MBH"). A schedule row runs further,
# and is cut at the next tag anyway.
RATING_WINDOW_CHARS = 40
# "SET @ 0.5 GPM" is a balancing valve's setting printed near the tag (Madison 9086 P202: FD-1, a floor drain).
_VALVE_SETTING = re.compile(r"\bSET\s*(?:@|AT|TO)\s*$")
# "4\" ST TO RD-3" over "4\" ST (125GPM)": the flow of the pipe printed there, not of the drain (7528).
_PIPE_FLOW = re.compile(r"\d\s*[\"”]\s*[A-Z-]{1,6}\s*\(\s*$")
_NECK_SIZE = re.compile(r"\d{1,2}\s*\"?\s*[ØΦ]|(?<![\d/])\d{1,2}\s*[X/]\s*\d{1,2}(?![\d/])")
# Words that make two ratings of one unit two different QUANTITIES of one piece
# of equipment: "RTU-3 HEATING INPUT 100 MBH" on one sheet and "RTU-3 HEATING
# OUTPUT 80 MBH" on another agree; each pair below is one such family.
_RATING_QUALIFIER = re.compile(
    r"\b(INPUT|OUTPUT|MIN(?:IMUM)?|MAX(?:IMUM)?|SUPPLY|EXHAUST|RETURN|OUTSIDE|SENSIBLE|TOTAL|LATENT|"
    r"HEATING|COOLING|SUMMER|WINTER|PRIMARY|SECONDARY)\b"
)
_QUALIFIER_GROUPS = (
    frozenset({"INPUT", "OUTPUT"}),
    frozenset({"MIN", "MAX"}),
    frozenset({"SUPPLY", "EXHAUST", "RETURN", "OUTSIDE"}),
    frozenset({"SENSIBLE", "TOTAL", "LATENT"}),
    frozenset({"HEATING", "COOLING"}),
    frozenset({"SUMMER", "WINTER"}),
    frozenset({"PRIMARY", "SECONDARY"}),
)


def rating_qualifiers(text: str, start: int, end: int) -> frozenset[str]:
    """The qualifier words printed between a tag and its rating, or just after
    the rating ("100 MBH INPUT"). Pure."""
    window = text[start : end + 12].upper()
    return frozenset({"MINIMUM": "MIN", "MAXIMUM": "MAX"}.get(w, w) for w in _RATING_QUALIFIER.findall(window))


def different_quantities(qualifiers_by_value: dict[float, list[frozenset[str]]]) -> bool:
    """Whether the values are different quantities rather than a disagreement:
    every occurrence of every value names exactly one member of one qualifier
    family, and at least two values name different members. Pure."""
    for group in _QUALIFIER_GROUPS:
        named: set[str] = set()
        for occurrences in qualifiers_by_value.values():
            per_value = {q for qs in occurrences for q in qs & group}
            if not occurrences or len(per_value) != 1 or any(not (qs & group) for qs in occurrences):
                break
            named |= per_value
        else:
            if len(named) >= 2:
                return True
    return False


def _rating_value(text: str) -> float:
    text = text.replace(" ", "-")
    if "-" in text and "/" in text:
        whole, frac = text.split("-", 1)
        num, den = frac.split("/")
        return float(whole) + float(num) / float(den)
    if "/" in text:
        num, den = text.split("/")
        return float(num) / float(den)
    return float(text)


def tag_ratings(text: str) -> list[tuple[str, str, float, str, int, int]]:
    """(tag, unit, value, value as printed, start, end) for every tag with ONE
    rating of a unit printed straight after it. Two ratings of one unit after
    the same tag (a schedule row with INPUT and OUTPUT MBH) say nothing about
    which one belongs to it, so neither is taken."""
    upper = _upper(text)
    tags = list(_TAG.finditer(upper))
    out = []
    for i, m in enumerate(tags):
        if upper[: m.start()].rstrip()[-1:] in ('"', "”"):
            continue  # "4\"FCO-2": a fitting of its pipe size, and the flow near it is the pipe's
        stop = min(m.end() + RATING_WINDOW_CHARS, tags[i + 1].start() if i + 1 < len(tags) else len(upper))
        window = upper[m.end() : stop]
        by_unit: dict[str, list[re.Match]] = {}
        for r in _RATING.finditer(window):
            unit = "TONS" if r.group(2) == "TON" else r.group(2)
            by_unit.setdefault(unit, []).append(r)
        for unit, found in by_unit.items():
            if len(found) != 1:
                continue
            r = found[0]
            if _VALVE_SETTING.search(window[: r.start()]) or _PIPE_FLOW.search(window[: r.start()]):
                continue
            try:
                value = _rating_value(r.group(1))
            except (ValueError, ZeroDivisionError):
                continue
            out.append((m.group(1), unit, value, f"{r.group(1)} {unit}", m.start(), m.end() + r.end()))
    return out


def tag_value_conflicts(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    """One tag, two ratings of one unit, on two different SHEETS.

    Entity matching first, comparison second: the tag is what makes the two
    numbers about the same piece of equipment — RTU-3 on the gas riser, RTU-3
    on the roof piping plan. Within one sheet a second value is more likely a
    second quantity (input and output) than a disagreement, so a conflict must
    cross sheets. Ratings in a unit that rates equipment only; a pipe size or
    a dimension beside a tag describes something else.

    Blind spot, stated: a schedule pasted into the sheet as a PICTURE has no
    text to read. JETRIGHT's M0.02 equipment schedules and E0.05 panel
    schedules are images, so CF-2's 2 HP against 2-1/2 HP (a reviewer's RFI on
    that set) is not visible to this check."""
    notes: list[str] = []
    by_page = {p.id: p for p in pages}
    seen: dict[tuple[str, str], dict[float, list[tuple[Page, Chunk, str, int, int]]]] = {}
    outlets: set[str] = set()
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if page is None:
            continue
        upper = _upper(chunk.text)
        for tag, unit, value, printed, start, end in tag_ratings(chunk.text):
            # "TG-1 14/8 400 CFM": a grille's neck size, so TG-1 is a TYPE and
            # each one is set to its own room's airflow.
            if unit == "CFM" and _NECK_SIZE.search(upper[start + len(tag) : end - len(printed) + 1]):
                outlets.add(tag)
            seen.setdefault((tag, unit), {}).setdefault(round(value, 3), []).append((page, chunk, printed, start, end))

    findings: list[Finding] = []
    for (tag, unit), values in sorted(seen.items()):
        if len(values) < 2 or (unit == "CFM" and tag in outlets):
            continue
        if different_quantities({v: [rating_qualifiers(chunk.text, start, end) for _, chunk, _, start, end in places]
                                 for v, places in values.items()}):
            continue
        sheets_of = {v: {page.id for page, *_ in places} for v, places in values.items()}
        # Two values on ONE sheet: a type label (DL-1 at 220 and 225 CFM in two
        # rooms) or two quantities of one unit (AHU-1's two coils, 90 and 12
        # GPM). Either way the sheets are not disagreeing.
        if any(len([v for v in sheets_of if pid in sheets_of[v]]) > 1 for pid in set().union(*sheets_of.values())):
            continue
        all_sheets = set().union(*sheets_of.values())
        if len(all_sheets) < 2:
            continue  # one sheet: input and output, or two units of one kind
        # Most-repeated value first, so the odd one out reads last.
        ordered = sorted(values, key=lambda v: (-len(sheets_of[v]), v))
        evidence: list[dict] = []
        said: list[str] = []
        for v in ordered:
            places = values[v]
            sheets = sorted({page_label(page) for page, *_ in places})
            said.append(f"{places[0][2]} on {', '.join(sheets)}")
            for page, chunk, printed, start, end in places:
                if sum(1 for e in evidence if e.get("_value") == v) >= 2 or len(evidence) >= MAX_EVIDENCE:
                    continue
                item = _evidence(page, chunk, _quote(chunk.text, start, end),
                                 term=chunk.text[start:start + len(tag)], near=printed.split()[0])
                item["_value"] = v
                evidence.append(item)
        for item in evidence:
            item.pop("_value", None)
        # A value repeated on two sheets against one odd sheet is the shape of a
        # real disagreement (two drawings agree, one does not).
        confidence = "high" if max(len(s) for s in sheets_of.values()) >= 2 else "medium"
        noun = _UNIT_NOUN.get(unit, "rating")
        subject = f"{tag} {noun} differs between drawings"
        question = (
            f"{tag} is labelled {'; '.join(said)}. Please confirm the required {noun} for {tag} "
            "and coordinate the drawings."
        )
        findings.append(
            Finding(
                check_type="tag_value_conflict",
                fingerprint=fingerprint("tag_value_conflict", tag, unit),
                confidence=confidence,
                subject=subject,
                question=question,
                evidence=evidence,
                facts={"tag": tag, "unit": unit, "values": said},
            )
        )
    return _cap("tag_value_conflict", findings, notes), notes


def _cap(check_type: str, findings: list[Finding], notes: list[str]) -> list[Finding]:
    """Strongest first, then cut — and SAY it was cut."""
    findings.sort(key=lambda f: _RANK[f.confidence])
    if len(findings) > MAX_FINDINGS_PER_CHECK:
        notes.append(
            f"{doc_errors.check_label(check_type)}: {len(findings)} found; only the "
            f"{MAX_FINDINGS_PER_CHECK} strongest are listed."
        )
        return findings[:MAX_FINDINGS_PER_CHECK]
    return findings


def run_all(
    pages: list[Page], chunks: list[Chunk], grids: list | None = None, only: set[str] | None = None
) -> tuple[list[Finding], list[str]]:
    """Every check, in a fixed order. Returns (findings, notes).

    `grids` is what `rfi_scan.load_grids` read out of the PDFs — the one check
    that needs geometry rather than text. None means it could not be read
    (the check is switched off, or storage failed), which is reported rather
    than confused with "no grids found".

    `only` is the check types a scoped scan asked for (scan_scope.check_types);
    None runs every check. A check left out is not run at all — its earlier
    findings are the caller's to keep, never to remove as resolved.
    """
    # Imported here: rfi_grid builds on this module's Finding and helpers.
    import rfi_grid

    wanted = (lambda check_type: True) if only is None else (lambda check_type: check_type in only)
    findings: list[Finding] = []
    notes: list[str] = []
    for check_type, check in (
        ("dangling_reference", dangling_references),
        ("unscheduled_mark", unscheduled_marks),
        ("schedule_not_used", schedules_never_used),
        ("open_item_note", open_item_notes),
        ("tag_value_conflict", tag_value_conflicts),
    ):
        if not wanted(check_type):
            continue
        found, said = check(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("grid_mismatch"):
        if grids is None:
            notes.append("Grid check did not run: the drawings' grid bubbles were not read for this scan.")
        else:
            found, said = rfi_grid.grid_mismatches(pages, grids)
            findings.extend(found)
            notes.extend(said)
    if wanted("undefined_tag"):
        import undefined_tags

        found, said = undefined_tags.undefined_tags(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("door_not_on_plan"):
        import door_tags

        found, said = door_tags.doors_not_on_plans(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("deferral_loop"):
        import deferral_loops

        found, said = deferral_loops.deferral_loops(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("stair_gap"):
        import stairs

        found, said = stairs.stair_gaps(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("concrete_item_no_detail"):
        import no_detail

        found, said = no_detail.items_without_detail(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("datum_conflict"):
        import datums

        found, said = datums.datum_conflicts(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("roof_plan_missing"):
        import roof_plans

        found, said = roof_plans.missing_roof_plans(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("schedule_missing"):
        import missing_schedules

        found, said = missing_schedules.missing_schedules(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("base_plate_missing"):
        import base_plates

        found, said = base_plates.missing_base_plates(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("existing_foundation_joint"):
        import existing_joints

        found, said = existing_joints.existing_foundation_joints(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("design_delegated_drawn"):
        import pits

        found, said = pits.delegated_and_drawn(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("pit_base_missing"):
        import pits

        found, said = pits.pits_with_no_base(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("expansion_joint_no_floor"):
        import expansion_joints

        found, said = expansion_joints.joints_with_no_floor(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("pit_depth_conflict"):
        import pit_depths

        found, said = pit_depths.pit_depth_conflicts(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("slab_thickness_conflict"):
        import sog_thickness

        found, said = sog_thickness.slab_thickness_conflicts(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("element_value_conflict"):
        import two_values

        found, said = two_values.element_value_conflicts(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("level_elevation_conflict"):
        import level_elevations

        found, said = level_elevations.level_elevation_conflicts(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("footing_top_at_slab"):
        import footing_tops

        found, said = footing_tops.footing_tops_at_slab(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("mark_note_conflict"):
        import mark_notes

        found, said = mark_notes.mark_note_conflicts(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if wanted("illegible_schedule"):
        findings.extend(illegible_schedules(pages))
    if wanted("missing_plan_level"):
        import plan_series

        found, said = plan_series.missing_plan_levels(pages, chunks)
        findings.extend(found)
        notes.extend(said)
    if grids:
        findings, dropped = without_grid_names(findings, grids)
        if dropped:
            notes.append(f"{len(dropped)} mark(s) left out because the project names a grid line the same "
                         f"({', '.join(sorted(dropped)[:6])}): a grid bubble in a section is not a schedule mark.")
    for finding in findings:
        mark_ocr(finding)
    return findings, notes


def without_grid_names(findings: list[Finding], grids) -> tuple[list[Finding], set[str]]:
    """Unscheduled-mark findings whose mark is one of THIS project's grid
    line names, removed. Pure. Leland names its lines A1 .. A8 and BA .. BK, so
    a section's grid bubble "A8" read as kicker-brace mark A8 "missing from the
    KICKER BRACE ANGLE SCHEDULE". The names come from the grids read off the
    project's own sheets, so this holds for any set."""
    names = {normalize(label) for g in grids for label in (*g.along_x, *g.along_y)}
    kept, dropped = [], set()
    for f in findings:
        mark = (f.facts or {}).get("mark") if f.check_type == "unscheduled_mark" else None
        if mark and normalize(mark) in names:
            dropped.add(mark)
        else:
            kept.append(f)
    return kept, dropped


# --- OCR-read findings ------------------------------------------------------------


# Checks whose CONTEXT decides the finding: "no row for PC4" rests on the
# schedule as much as the plan, and an OCR-read schedule may have missed a row.
DECIDED_BY_CONTEXT = {"unscheduled_mark"}


def mark_ocr(finding: Finding) -> None:
    """A finding whose problem was READ by OCR (words drawn as shapes) is at
    most MEDIUM and says so in its question: an OCR misread is a false
    finding, and the reader must know to look at the sheet before asking."""
    deciding = ("finding", "context") if finding.check_type in DECIDED_BY_CONTEXT else ("finding",)
    read = sorted({e.get("sheetNumber") or f"page {e.get('pageNumber')}"
                   for e in finding.evidence
                   if e.get("source") == "ocr" and e.get("role", "finding") in deciding})
    if not read:
        return
    if finding.confidence == "high":
        finding.confidence = "medium"
    finding.facts["readByOcr"] = read
    finding.question += (
        f" (The text on {', '.join(read)} is drawn as shapes and was read by OCR. Check it against the sheet.)"
    )


# --- Check 5: schedules pasted as pictures too coarse to read ------------------


def illegible_schedules(pages: list[Page]) -> list[Finding]:
    """One finding per sheet carrying pictures page_ocr.py measured as too
    coarse to read: placed under ILLEGIBLE_DPI, visibly full of text, and
    most of that text unreadable. Nothing is guessed off them — E0.05's panel
    schedules are where JETRIGHT's CF-2 horsepower lives, and a value read off
    a 67 DPI picture would be a confident wrong RFI. The question a reviewer
    asks is for a legible copy."""
    out = []
    for page in pages:
        pics = [p for p in page.illegible_pictures if p.get("b")]
        if not pics:
            continue
        sheet = page.sheet_number or f"page {page.combined_page_number or page.page_number}"
        dpi = round(min(p.get("dpi", 0) for p in pics))
        n = len(pics)
        evidence = [
            {
                "documentId": page.document_id,
                "pageNumber": page.page_number,
                "combinedPageNumber": page.combined_page_number,
                "sheetNumber": page.sheet_number,
                "bbox": {"x": p["b"][0], "y": p["b"][1], "width": p["b"][2] - p["b"][0], "height": p["b"][3] - p["b"][1]},
                "quote": f"picture placed at about {round(p.get('dpi', 0))} DPI; "
                         f"{p.get('readable', 0)} of {p.get('lines', 0)} text lines readable",
                "role": "finding",
            }
            for p in pics[:MAX_EVIDENCE]
        ]
        what = "a schedule" if n == 1 else f"{n} schedules"
        out.append(
            Finding(
                check_type="illegible_schedule",
                fingerprint=fingerprint("illegible_schedule", page.document_id, str(page.page_number)),
                confidence="medium",
                subject=f"{sheet}: {what} pasted as {'a picture' if n == 1 else 'pictures'} too coarse to read",
                question=(
                    f"{sheet} shows {what} pasted as {'a picture' if n == 1 else 'pictures'} at about {dpi} DPI, "
                    "and most of the text cannot be read reliably, so the values cannot be checked against the "
                    f"other drawings. Please issue the {'schedule' if n == 1 else 'schedules'} on {sheet} as "
                    "legible text or at a readable resolution."
                ),
                evidence=evidence,
                facts={"sheet": sheet, "pictures": n, "dpi": dpi},
            )
        )
    return out
