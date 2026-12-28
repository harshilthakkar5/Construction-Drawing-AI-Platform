"""Check 4: grid lines the drawings name differently.

A structural plan and an architectural plan of the same building are drawn on
ONE set of grid lines. When the two disciplines number them differently — the
line the structural sheet calls 6 is the architectural sheet's 9 — every
layout crew, every formwork drawing and every BIM model has to pick one, and
that is an RFI a contractor really did send ("CONFIRM THE GRID LAYOUT").

It is found from the PDF's GEOMETRY, never from text or a model. `grid.py`
reads each grid bubble — a drawn circle holding one label — and groups them by
drawing style, so a sheet that carries two grids (its own, and an
architectural background in another colour) yields two systems. Annotations
are stripped before any of it (`grid.without_markup`): a finding comes from the
drawings as issued, never from someone's markup of them. Two systems are then
laid over each other, and a line that sits in the same place in both under two
different names is the finding. The evidence is the drawing itself: a bubble,
a position, a label.

Everything here is pure — systems in, findings out — so the alignment rules
are tested without a PDF. `rfi_scan.load_grids` is the part that reads PDFs.

Precision first, like every check in rfi_checks:

  * Two systems are compared only after a TRANSLATION aligns them, and the
    alignment must be unambiguous. A grid on a regular bay lines up with a
    copy of itself shifted by one bay nearly as well as with the original, and
    that shift renames every line — the one false finding this check could
    produce in bulk. So the best offset must beat the runner-up by
    MIN_MARGIN lines, or nothing is reported.
  * No scale search, and no comparison ACROSS scales. Two pages are compared
    only when they print a common drawing scale (`scales`, read off the page's
    own `1/8" = 1'-0"` text). Without that rule a translation still "aligns"
    two grids at different scales whenever four lines happen to fall on four
    others, and renames all of them: S1.102 (an overall plan at 1/8") against
    A3.36 (two enlarged 1/4" details) was reported as grid 4 = grid 1, on two
    sheets that name every line identically. An enlarged plan beside an
    overall plan is now a missed finding, the direction an error here is
    allowed to fall.
  * A grid whose label appears at two DIFFERENT positions on its axis is not
    one grid but several views on one sheet (two enlarged details side by
    side, each with its own A and B). Its positions are paper-space
    coincidences, so it is not compared with another page at all.
  * Across pages, only sheets of DIFFERENT disciplines are compared (or a
    sheet whose discipline is unknown). Two structural levels whose grids
    differ are usually two parts of a building, not a naming dispute.
  * On ONE page, two styles are always compared — and must align at zero
    offset, since they are drawn on the same sheet. That is the strongest
    form: the drawing prints both names on the same line.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from grid import BUILDING_LINE
from rfi_checks import MAX_EVIDENCE, Finding, Page, _cap, fingerprint, page_label

CHECK_TYPE = "grid_mismatch"

# Two bubbles are on the same line when their positions agree within this,
# in points after alignment. At 1/8" = 1'-0" that is about four inches — far
# tighter than any two distinct grid lines, looser than a bubble's centring.
MATCH_TOL_PT = 3.0
# Lines a pair must share before an alignment means anything.
MIN_MATCHED = 4
# ...and the share of the smaller system that must line up. A partial plan
# showing four lines of a forty-line grid can align almost anywhere.
MIN_MATCHED_SHARE = 0.5
# How many more lines the best offset must match than the runner-up. One is
# what a one-bay shift of a regular grid costs, so one is not enough.
MIN_MARGIN = 2
# Grids compared at most. A grid is kept PER SHEET (scale and discipline are per
# sheet), so this counts gridded sheets, not distinct namings: 80 cut the UT Law
# set (351 sheets, 103 grids) before its architectural sheets when the structural
# set was uploaded first, and RFI 002 depended on upload order. A pair is cheap.
MAX_SYSTEMS = 600
# A label's bubbles further apart than this ALONG its axis are two different
# lines that share a name — two viewports, not one grid. The two ends of one
# line differ by a few points (S2.105's H: 18pt for a kinked line); two views
# of the same building sit hundreds of points apart.
REPEAT_PT = 60.0
# Two printed scales are the same scale within this fraction.
SCALE_TOL = 0.02


@dataclass(frozen=True)
class GridSystem:
    """One grid on one page, in display points (see grid.styled_systems)."""

    page_id: str
    style: str
    along_x: dict[str, float]
    along_y: dict[str, float]
    # Every bubble of each label, [x0, y0, x1, y1] — both ends of a line.
    bubbles: dict[str, list[list[float]]] = field(default_factory=dict, hash=False, compare=False)
    # The page's display -> unrotated matrix (6 floats). Everything above is
    # in DISPLAY space; an evidence box is stored UNROTATED, the space chunk
    # boxes and PDF annotations use. None for a system read without it — an
    # unrotated page, where the two spaces are the same.
    to_unrotated: tuple | None = field(default=None, hash=False, compare=False)
    # Every drawing scale the page prints, in points per foot
    # (plan_match.page_scales). Empty when none was read — or for a system
    # cached before scales were stored, which compares as before.
    scales: tuple[float, ...] = field(default=(), hash=False, compare=False)
    # Labels read by OCR (grid.ocr_systems): evidence says so, and rfi_checks.mark_ocr caps the finding.
    ocr: bool = field(default=False, hash=False, compare=False)

    def _centres(self, label: str, i: int) -> list[float]:
        return [(r[i] + r[i + 2]) / 2 for r in self.bubbles.get(label, [])]

    def _repeats_on(self, axis: str) -> bool:
        i = 0 if axis == "along_x" else 1
        return any((c := self._centres(label, i)) and max(c) - min(c) > REPEAT_PT for label in getattr(self, axis))

    def repeats_a_label(self) -> bool:
        """True when one label is bubbled at two places on its axis: several
        views on one sheet, not one grid (see REPEAT_PT)."""
        return self._repeats_on("along_x") or self._repeats_on("along_y")

    def usable_axes(self) -> tuple[str, ...]:
        """The axes whose positions can be laid over another sheet. On a sheet
        of several views, an axis whose labels repeat is paper-space and is
        never compared; the OTHER axis is kept only when every one of its lines
        is bubbled more than once at one position — the views share it (9782
        Parks A101: a first-floor and a mezzanine plan stacked, every numbered
        line bubbled over both at one x, the lettered lines at two heights).
        Two side-by-side details bubbling a line once each say nothing about
        the other axis (S1.102 against A3.36), so that sheet is not compared."""
        axes = ("along_x", "along_y")
        # One number cannot name a line each way: whole numbers on both axes are
        # the DETAIL numbers of a detail sheet (7952 M-501, F-500), not a grid.
        both = {*self.along_x, *self.along_y}
        if len(self.along_x.keys() & self.along_y.keys()) >= 2 and all(label.isdigit() for label in both):
            return ()
        if not self.repeats_a_label():
            return axes
        i = {"along_x": 0, "along_y": 1}
        return tuple(a for a in axes if not self._repeats_on(a) and getattr(self, a)
                     and all(len(self._centres(label, i[a])) >= 2 for label in getattr(self, a)))


def share_a_scale(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    """Whether two pages print a common drawing scale. Unknown on either side
    is not a disagreement — a sheet printing no scale compares as it always
    did."""
    if not a or not b:
        return True
    return any(abs(x - y) <= SCALE_TOL * max(x, y) for x in a for y in b)


@dataclass(frozen=True)
class Alignment:
    offset: float
    # (label in a, label in b) for every line the two share.
    pairs: tuple[tuple[str, str], ...]


def _positions(axis: dict[str, float]) -> list[tuple[float, str]]:
    return sorted((pos, label) for label, pos in axis.items())


def _match(a: list[tuple[float, str]], b: list[tuple[float, str]], offset: float) -> list[tuple[str, str]]:
    """Each line of `a` paired with the nearest line of `b` within tolerance,
    each `b` line used once."""
    used: set[int] = set()
    pairs = []
    # A line drawn with TWO names sits at one position under both: the
    # client's structural sheets bubble one line "2.3" at its left end and
    # "2.4" at its right. Nearest-first paired the architectural "2.3" with
    # whichever came first, and the scan asked which naming governs
    # "2.3 = 2.4" — a line both drawings call 2.3. So within tolerance the
    # same name wins — and it wins FIRST, across the whole axis: JETRIGHT's
    # A1.01 bubbles one line both E and F (2270.3 and 2270.6pt); taken in
    # position order its E claimed M1.02's F before its own F could, and the
    # scan reported "E = F" between two sheets that both call the line F.
    taken_a: set[int] = set()
    for i, (pos, label) in enumerate(a):
        same = [j for j, (other, other_label) in enumerate(b)
                if j not in used and other_label == label and abs(other - (pos + offset)) <= MATCH_TOL_PT]
        if same:
            used.add(same[0])
            taken_a.add(i)
            pairs.append((label, label))
    for i, (pos, label) in enumerate(a):
        if i in taken_a:
            continue
        best, best_d = None, MATCH_TOL_PT
        for j, (other, other_label) in enumerate(b):
            d = abs(other - (pos + offset))
            if j not in used and d <= best_d:
                best, best_d = j, d
        if best is not None:
            used.add(best)
            pairs.append((label, b[best][1]))
    return pairs


def align(a: dict[str, float], b: dict[str, float], fixed_offset: float | None = None) -> Alignment | None:
    """The translation that lays `a` over `b`, or None when there is no
    unambiguous one.

    Candidate offsets are every pairwise difference, voted into bins one
    tolerance wide — the offset most line pairs agree on. The top two distinct
    candidates are then matched exactly, and the best must win by MIN_MARGIN.
    `fixed_offset` skips the search: two grids on one sheet are drawn in one
    coordinate system, so the only offset that can mean anything is zero.
    """
    pa, pb = _positions(a), _positions(b)
    smaller = min(len({round(p) for p, _ in pa}), len({round(p) for p, _ in pb}))
    if smaller < MIN_MATCHED:
        return None
    need = max(MIN_MATCHED, int(MIN_MATCHED_SHARE * smaller + 0.999))

    if fixed_offset is not None:
        pairs = _match(pa, pb, fixed_offset)
        return Alignment(fixed_offset, tuple(pairs)) if len(pairs) >= need else None

    votes: Counter[int] = Counter()
    for pos_a, _ in pa:
        for pos_b, _ in pb:
            votes[round((pos_b - pos_a) / MATCH_TOL_PT)] += 1
    # A bin and its neighbours: a true offset landing on a bin edge splits its
    # votes, and the pair would lose to a lucky single bin.
    scored = sorted(
        ((votes[k - 1] + votes[k] + votes[k + 1], k) for k in votes), reverse=True
    )
    candidates: list[tuple[int, float, list[tuple[str, str]]]] = []
    tried: list[int] = []
    for _, k in scored:
        if any(abs(k - t) <= 2 for t in tried):
            continue
        tried.append(k)
        # Refine: the median of each of the three bins that scored k, and keep
        # whichever matches most. One median over all three was pulled off the
        # true offset: JETRIGHT's A1.01 against S2.01 is -27.3pt, just across
        # the edge into bin -9 while bin -8 won the vote, so the median landed
        # at -22.8, matched 2 lines instead of 17, and the whole lettered axis
        # renamed one step (A1.01's U is S2.01's T) went unreported.
        best_here: tuple[int, float, list[tuple[str, str]]] | None = None
        for bin_ in (k - 1, k, k + 1):
            diffs = sorted(
                pos_b - pos_a
                for pos_a, _ in pa
                for pos_b, _ in pb
                if round((pos_b - pos_a) / MATCH_TOL_PT) == bin_
            )
            if not diffs:
                continue
            offset = diffs[len(diffs) // 2]
            pairs = _match(pa, pb, offset)
            if best_here is None or len(pairs) > best_here[0]:
                best_here = (len(pairs), offset, pairs)
        candidates.append(best_here)
        if len(tried) >= 6:
            break
    candidates.sort(key=lambda c: -c[0])
    best = candidates[0]
    runner_up = candidates[1][0] if len(candidates) > 1 else 0
    if best[0] >= need and best[0] - runner_up < MIN_MARGIN:
        # A tie only: retry each candidate at every half point across its bins.
        # When two kinds of line sit a few points apart on the two sheets, the
        # offset fitting both lies BETWEEN the medians (9782 Parks A101 over
        # S200: numbered lines agree at 182.7pt, building lines at 187, and 185
        # fits all eleven). Never run on a clear win: there a scan reaches the
        # tolerance's edge for coincidences (JETRIGHT's F read as D).
        candidates = sorted((_scan(pa, pb, c[1], c) for c in candidates), key=lambda c: -c[0])
        best = candidates[0]
        runner_up = candidates[1][0] if len(candidates) > 1 else 0
    if best[0] < need or best[0] - runner_up < MIN_MARGIN:
        return None
    return Alignment(best[1], tuple(best[2]))


def _scan(pa, pb, around: float, best: tuple) -> tuple:
    """The most lines matched at any half point within a bin and a half of `around`."""
    for i in range(-9, 10):
        offset = around + i * MATCH_TOL_PT / 6
        pairs = _match(pa, pb, offset)
        if len(pairs) > best[0]:
            best = (len(pairs), offset, pairs)
    return best


def _renamed(alignment: Alignment | None) -> list[tuple[str, str]]:
    if alignment is None:
        return []
    return [(x, y) for x, y in alignment.pairs if x != y]


def another_size(a: dict[str, float], b: dict[str, float]) -> bool:
    """The lines two sheets name alike sit in the same proportions at another size: one
    naming at two scales, whatever scale each title block prints (9782 S300 is drawn at
    1" = 20' under a printed 1/8", and P101B1's line 13 fell on its 23.7). Pure."""
    both = sorted((a[k], b[k]) for k in a if k in b)
    if len(both) < 4 or both[-1][0] - both[0][0] < 1:
        return False
    (x0, y0), (x1, y1) = both[0], both[-1]
    k = (y1 - y0) / (x1 - x0)
    return abs(k - 1) > 0.05 and all(abs(y0 + k * (x - x0) - y) <= 2 for x, y in both)


PLAN_KINDS = ("plan", "enlarged_plan")


def _comparable(a: GridSystem, b: GridSystem, pages: dict[str, Page]) -> bool:
    if a.page_id == b.page_id:
        return a.style != b.style
    da, db = pages[a.page_id].discipline, pages[b.page_id].discipline
    if not (da is None or db is None or da != db):
        return False
    # An elevation or section bubbles the lines of ONE face, positioned along
    # that face: laid over a plan by position it renames lines by coincidence
    # (Leland's exterior elevation A3.10 "named" plan line A7 as AL). A sheet
    # whose kind was not read yet compares as before.
    if any(pages[s.page_id].sheet_kind not in (None, *PLAN_KINDS) for s in (a, b)):
        return False
    return share_a_scale(a.scales, b.scales) and bool(set(a.usable_axes()) & set(b.usable_axes()))


def _signature(system: GridSystem) -> tuple:
    """Grids that name the same lines the same way, at the same spacing, are
    one grid for this check — every floor plan of a tower shares one."""

    def shape(axis: dict[str, float]) -> tuple:
        if not axis:
            return ()
        origin = min(axis.values())
        return tuple(sorted((label, round((pos - origin) / MATCH_TOL_PT)) for label, pos in axis.items()))

    return (shape(system.along_x), shape(system.along_y))


def _axis_word(pairs: list[tuple[str, str]]) -> str:
    """"numbered" or "lettered" — how a reader names an axis, whichever way
    the sheet is turned."""
    letters = sum(1 for x, _ in pairs if x[:1].isalpha())
    return "lettered" if letters * 2 > len(pairs) else "numbered"


def _system_name(system: GridSystem, pages: dict[str, Page], same_page: bool) -> str:
    label = page_label(pages[system.page_id])
    return f"{label} ({system.style.split()[0]} grid bubbles)" if same_page else label


def _bubble_row(system: GridSystem, labels: list[str], axis: str) -> dict | None:
    """The box around the renamed labels' bubbles at ONE end of their lines.

    A line is bubbled at both ends, so the renamed labels sit in two (or more)
    rows of bubbles across the sheet. The row holding most of them is the one
    a reviewer is sent to; a box around all of them would highlight the sheet.
    """
    # Bubbles of lines placed along x share a y, and the other way round.
    cross = 1 if axis == "along_x" else 0
    rows: list[list[list[float]]] = []
    for rect in sorted(
        (rect for label in labels for rect in system.bubbles.get(label, [])),
        key=lambda rect: (rect[cross] + rect[cross + 2]) / 2,
    ):
        middle = (rect[cross] + rect[cross + 2]) / 2
        if rows and abs(middle - (rows[-1][-1][cross] + rows[-1][-1][cross + 2]) / 2) <= MATCH_TOL_PT * 2:
            rows[-1].append(rect)
        else:
            rows.append([rect])
    if not rows:
        return None
    best = max(rows, key=len)
    x0, y0 = min(r[0] for r in best), min(r[1] for r in best)
    x1, y1 = max(r[2] for r in best), max(r[3] for r in best)
    return unrotated_box(system, x0, y0, x1, y1)


def unrotated_box(system: GridSystem, x0: float, y0: float, x1: float, y1: float) -> dict:
    """A display-space rectangle as the stored evidence box. On a rotated sheet
    the two spaces differ, and a box left in display space puts the reviewer's
    highlight — and the cloud on a marked-up RFI — on the wrong part of the
    drawing (A3.01, /Rotate 90: the title-block strip instead of the grid)."""
    if system.to_unrotated:
        import fitz

        r = fitz.Rect(x0, y0, x1, y1) * fitz.Matrix(*system.to_unrotated)
        r.normalize()
        x0, y0, x1, y1 = r.x0, r.y0, r.x1, r.y1
    return {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}


def _evidence(system: GridSystem, page: Page, labels: list[str], name: str, axis: str) -> dict:
    shown = ", ".join(labels[:14]) + ("…" if len(labels) > 14 else "")
    return {
        "documentId": page.document_id,
        "pageNumber": page.page_number,
        "combinedPageNumber": page.combined_page_number,
        "sheetNumber": page.sheet_number,
        "bbox": _bubble_row(system, labels, axis),
        "chunkId": None,
        "quote": f"{name}: grid lines {shown}",
        "role": "finding",
        **({"source": "ocr"} if system.ocr else {}),
    }


def grid_mismatches(pages: list[Page], systems: list[GridSystem]) -> tuple[list[Finding], list[str]]:
    notes: list[str] = []
    by_page = {p.id: p for p in pages}
    systems = [s for s in systems if s.page_id in by_page]
    if not systems:
        notes.append(
            "Grid check found no grid bubbles on any sheet (a circle holding one "
            "grid label, three or more on a line), so no grid could be compared."
        )
        return [], notes

    # One representative per distinct grid, keeping every page it appears on
    # so evidence can point at more than one sheet.
    unique: dict[tuple, GridSystem] = {}
    for system in systems:
        unique.setdefault((_signature(system), system.page_id, system.style), system)
    reps = list(unique.values())
    if len(reps) > MAX_SYSTEMS:
        notes.append(
            f"Grid check: {len(reps)} distinct grids found; only the first "
            f"{MAX_SYSTEMS} were compared."
        )
        reps = reps[:MAX_SYSTEMS]

    # A line with two names (S2.105's "2.3" at one end, "2.4" at the other) is
    # one line: which name a pair of sheets matched depended on fractions of a
    # point, so one dispute was filed under different fingerprints run to run.
    # Every name is written with both ("2.3/2.4") before it is compared or kept.
    aliases = line_aliases(systems, by_page)

    def canon(system: GridSystem, name: str) -> str:
        pair = next((g for g in aliases.get(_discipline(by_page[system.page_id]), ()) if name in g), None)
        return "/".join(sorted(pair)) if pair else name

    # fingerprint -> accumulating finding
    found: dict[str, dict] = {}
    other_scale: set[tuple[str, str]] = set()
    several_views: set[str] = set()
    for i, a in enumerate(reps):
        for b in reps[i + 1 :]:
            if a.page_id != b.page_id:
                for system in (a, b):
                    if len(system.usable_axes()) < 2:
                        several_views.add(page_label(by_page[system.page_id]))
            if not _comparable(a, b, by_page):
                if a.page_id != b.page_id:
                    if not share_a_scale(a.scales, b.scales):
                        other_scale.add(tuple(sorted((page_label(by_page[a.page_id]), page_label(by_page[b.page_id])))))
                continue
            if _signature(a) == _signature(b):
                continue
            same_page = a.page_id == b.page_id
            if not same_page and any(another_size(getattr(a, axis), getattr(b, axis)) for axis in ("along_x", "along_y")):
                continue
            fixed = 0.0 if same_page else None
            for axis in ("along_x", "along_y"):
                if a.page_id != b.page_id and not (axis in a.usable_axes() and axis in b.usable_axes()):
                    continue
                alignment = align(getattr(a, axis), getattr(b, axis), fixed)
                # A building line drawn where the other sheet has a grid line is ordinary
                # drafting (Ops: BL-5 on 13/6), not a naming dispute; BL-1 = BL-2 still is.
                raw = [(x, y) for x, y in _renamed(alignment) if canon(a, x) != canon(b, y)
                       and bool(BUILDING_LINE.fullmatch(x)) == bool(BUILDING_LINE.fullmatch(y))]
                renamed = [(canon(a, x), canon(b, y)) for x, y in raw]
                if not renamed:
                    continue
                # Identity of the DISAGREEMENT, whichever sheet is listed
                # first: {6, 9} is the same finding from either side.
                key_pairs = sorted("~".join(sorted(pair)) for pair in renamed)
                fp = fingerprint(CHECK_TYPE, _axis_word(renamed), *key_pairs)
                entry = found.setdefault(
                    fp,
                    {
                        "a": a,
                        "b": b,
                        "renamed": renamed,
                        "shared": len(alignment.pairs),
                        "same_page": same_page,
                        "evidence": [],
                        "places": set(),
                    },
                )
                entry["same_page"] = entry["same_page"] or same_page
                for system, side in ((a, 0), (b, 1)):
                    place = (system.page_id, system.style)
                    # Every sheet is kept here, so the RFI can name them all;
                    # MAX_EVIDENCE applies when the finding is written.
                    if place in entry["places"]:
                        continue
                    entry["places"].add(place)
                    labels = [pair[side] for pair in raw]
                    name = _system_name(system, by_page, same_page)
                    item = _evidence(system, by_page[system.page_id], labels, name, axis)
                    # Which naming this sheet carries, for the merge: a
                    # plumbing plan drawn on the architect's grid belongs with
                    # the architectural sheets, whatever its own discipline.
                    item["_labels"] = [pair[side] for pair in renamed]
                    entry["evidence"].append(item)

    if other_scale:
        shown = ", ".join(f"{x} / {y}" for x, y in sorted(other_scale)[:6])
        notes.append(
            f"Grid check: {len(other_scale)} sheet pair(s) print different drawing scales and were not "
            f"compared ({shown}{'…' if len(other_scale) > 6 else ''}): an enlarged plan and an overall plan "
            "line up on paper only by coincidence."
        )
    if several_views:
        notes.append(
            "Grid check: " + ", ".join(sorted(several_views)[:6]) + " show the same grid label in two places "
            "(several views on one sheet), so only grid lines every view shares were compared with other sheets."
        )
    groups, singles = _merge_by_discipline(found, by_page, aliases)
    findings: list[Finding] = [_merged_finding(group, by_page) for group in groups]
    for fp, entry in singles.items():
        a, b, renamed = entry["a"], entry["b"], entry["renamed"]
        same_page = a.page_id == b.page_id
        name_a = _system_name(a, by_page, same_page)
        name_b = _system_name(b, by_page, same_page)
        word = _axis_word(renamed)
        listed = [f"{x} = {y}" for x, y in renamed]
        shown = "; ".join(listed[:14])
        if len(listed) > 14:
            shown += f"; and {len(listed) - 14} more"
        # A sheet printing both names on one line, or many lines renamed, is
        # the drawing stating the disagreement. One or two renamed lines
        # between two sheets can be two levels whose grids genuinely differ.
        if entry["same_page"] or len(renamed) >= 3:
            confidence = "high"
        elif entry["shared"] - len(renamed) >= MIN_MATCHED:
            confidence = "medium"
        else:
            confidence = "low"
        if same_page:
            subject = f"{page_label(by_page[a.page_id])} shows two grids with different {word} line names"
            where = (
                f"{page_label(by_page[a.page_id])} shows two sets of grid bubbles on the "
                f"same lines ({a.style} and {b.style})"
            )
        else:
            subject = f"Grid {word} lines named differently on {name_a} and {name_b}"
            where = f"{name_a} and {name_b} are drawn on the same grid lines"
        # Which side of each "x = y" is which, said once.
        key = (
            f"{a.style.split()[0]} = {b.style.split()[0]}"
            if same_page
            else f"{name_a} = {name_b}"
        )
        question = (
            f"{where}, but {len(renamed)} of them are named differently "
            f"({key}): {shown}. Please confirm which grid "
            "naming governs for layout and coordination, and whether the other "
            "drawings will be reissued to match."
        )
        findings.append(
            Finding(
                check_type=CHECK_TYPE,
                fingerprint=fp,
                confidence=confidence,
                subject=subject,
                question=question,
                evidence=[_public(e) for e in _pick_evidence([entry["evidence"]])],
                facts={
                    "sheets": [name_a, name_b],
                    "axis": word,
                    "renamedLines": listed[:20],
                    "sharedLines": entry["shared"],
                },
            )
        )
    return _cap(CHECK_TYPE, findings, notes), notes


def _discipline(page: Page) -> str:
    return (page.discipline or "unknown").replace("_", " ")


def line_aliases(systems: list[GridSystem], pages: dict[str, Page]) -> dict[str, set[frozenset[str]]]:
    """Per discipline, the pairs of names one drawn line carries (grid.shared_lines):
    UT Law's structural sheets bubble one line "2.3" at one end and "2.4" at
    the other, and "1.4"/"1.5" the same way. Only pairs — a group of three is
    an enlarged plan whose bubbles were all pushed to one edge. A pair another
    sheet of the discipline draws as two SEPARATE lines in the same direction is
    two lines (UT Law's 4 and 4.5: together on 2 sheets, apart on 10): kept, it
    read "4/4.5 = 6.3" and "4/4.5 = 6" and split RFI 002 into two RFIs. Only the
    same direction counts: the other one holds a two-named line's END bubbles,
    which are always apart (2.3 and 2.4 at the two ends of one row)."""
    from grid import shared_lines

    together: dict[tuple[str, str], set[frozenset[str]]] = {}
    seen: list[tuple[str, str, dict, set]] = []
    for system in systems:
        page = pages.get(system.page_id)
        if page is None:
            continue
        for direction, axis in (("x", system.along_x), ("y", system.along_y)):
            groups = {frozenset(g) for g in shared_lines(axis)}
            seen.append((_discipline(page), direction, axis, groups))
            for group in groups:
                if len(group) == 2:
                    together.setdefault((_discipline(page), direction), set()).add(group)
    for discipline, direction, axis, groups in seen:
        pairs = together.get((discipline, direction), set())
        for pair in list(pairs):
            if pair <= axis.keys() and pair not in groups:
                pairs.discard(pair)
    out: dict[str, set[frozenset[str]]] = {}
    for (discipline, _), pairs in together.items():
        out.setdefault(discipline, set()).update(pairs)
    return out


# Agreeing line pairs a finding needs before a disagreeing pair or two is read as a misread, not a second dispute.
MIN_AGREE = 6


def _merge_by_discipline(found: dict[str, dict], pages: dict[str, Page],
                         aliases: dict[str, set[frozenset[str]]] | None = None) -> tuple[list[dict], dict[str, dict]]:
    """One naming dispute between two disciplines is ONE RFI.

    Laid over each other sheet by sheet, the structural and architectural
    grids disagree on every pair of sheets and on both axes: the client's set
    produced five findings — S2.105/A3.01 numbered, S2.105/A3.01 lettered,
    A3.01/S2.107 numbered and twice lettered — where the team wrote one RFI,
    "Confirm the grid layout". So cross-page findings between the same two
    disciplines are merged when their renamings AGREE (architectural 9 is
    structural 6 in every one of them). A finding that contradicts the merged
    mapping is a different dispute and stays its own RFI, as does a finding
    between two grids on one sheet. A lone finding keeps its own fingerprint
    and wording, so an RFI already accepted from it is not proposed again.

    Returns (merged groups of two or more findings, everything else by
    fingerprint)."""
    by_pair: dict[tuple[str, str], list[tuple[str, dict]]] = {}
    singles: dict[str, dict] = {}
    for fp, entry in found.items():
        da, db = _discipline(pages[entry["a"].page_id]), _discipline(pages[entry["b"].page_id])
        if entry["same_page"] or da == db:
            singles[fp] = entry
            continue
        by_pair.setdefault(tuple(sorted((da, db))), []).append((fp, entry))

    aliases = aliases or {}

    def same(side: str, x: str, y: str) -> bool:
        return x == y or frozenset((x, y)) in aliases.get(side, set())

    groups = []
    for (left, right), members in by_pair.items():
        # Biggest disagreement first: it sets the mapping the others must match.
        # Ties by fingerprint, so the same sheets give the same finding every run.
        members.sort(key=lambda m: (-len(m[1]["renamed"]), m[0]))
        fwd: dict[str, str] = {}
        back: dict[str, str] = {}
        merged: list[dict] = []
        for fp, entry in members:
            flip = _discipline(pages[entry["a"].page_id]) != left
            oriented = [(y, x) if flip else (x, y) for x, y in entry["renamed"]]
            # A line with two names agrees with either of them: one sheet reads
            # the architect's 3.2 as structural 2.3, the next as 2.4, and both
            # are the same drawn line.
            clash = [(l, r) for l, r in oriented if not same(right, fwd.get(l, r), r) or not same(left, back.get(r, l), l)]
            # A pair or two that disagree among many that agree is a near-coincident secondary line read
            # off by one (UT Law S0.302's "5 = 8.2" beside fourteen pairs the dispute already has): the
            # same dispute, not a second RFI. Only the agreeing pairs join the mapping.
            agree = len(oriented) - len(clash)
            if clash and not (fwd and agree >= MIN_AGREE and len(clash) * 4 < len(oriented)):
                singles[fp] = entry
                continue
            for l, r in oriented:
                if (l, r) not in clash:
                    fwd.setdefault(l, r)
                    back.setdefault(r, l)
            merged.append((fp, entry))
        # One fingerprint seen on three or more sheets is still the whole
        # dispute (the same renaming between A3.01 and S2.105 and S0.302):
        # it is written as one, naming every sheet.
        if len(merged) == 1 and len(entry_sheets(merged[0][1])) < 3:
            fp, entry = merged[0]
            singles[fp] = entry
        elif merged:
            groups.append({"left": left, "right": right, "members": [e for _, e in merged], "mapping": fwd})
    return groups, singles


def _sheet_order(item: dict) -> tuple:
    # The sheet showing the most renamed lines first: it states the most of the dispute.
    return (-len(item.get("_labels") or ()), item.get("sheetNumber") or "", item["pageNumber"], item.get("quote") or "")


def _pick_evidence(sides: list[list[dict]]) -> list[dict]:
    """At most MAX_EVIDENCE items, taking turns between the namings and one per
    sheet before any sheet twice, so both namings and as many sheets as fit
    are shown — the same ones every run."""
    queues = [sorted(side, key=_sheet_order) for side in sides]
    out: list[dict] = []
    seen: set[tuple] = set()
    for repeat in (False, True):
        progress = True
        while progress and len(out) < MAX_EVIDENCE:
            progress = False
            for q in queues:
                for item in q:
                    sheet = (item["documentId"], item["pageNumber"])
                    if item in out or (sheet in seen and not repeat):
                        continue
                    out.append(item)
                    seen.add(sheet)
                    progress = True
                    break
                if len(out) >= MAX_EVIDENCE:
                    break
    return out


def entry_sheets(entry: dict) -> set[tuple]:
    return {(e["documentId"], e["pageNumber"]) for e in entry["evidence"]}


def _public(item: dict) -> dict:
    return {k: v for k, v in item.items() if not k.startswith("_")}


def _naming_side(page: Page, item: dict, left: str, right: str, mapping: dict[str, str]) -> str | None:
    """Which side of the dispute a sheet is listed under: its own discipline
    when that is one of the two, otherwise the naming its labels show.
    JETRIGHT's P1.03 and M1.02 draw the architect's grid; with only two lists
    to put them in, the merge raised KeyError: 'plumbing' and the whole scan
    failed."""
    own = _discipline(page)
    if own in (left, right):
        return own
    labels = set(item.get("_labels") or ())
    on_left, on_right = labels <= set(mapping), labels <= set(mapping.values())
    if on_left and not on_right:
        return left
    if on_right and not on_left:
        return right
    return None


def _merged_finding(group: dict, pages: dict[str, Page]) -> Finding:
    left, right, mapping = group["left"], group["right"], group["mapping"]
    # Every sheet drawn with each naming, read off the evidence: a grid shared
    # by several sheets of one discipline is compared once, and the RFI must
    # still name all of them.
    by_place = {(p.document_id, p.page_number): p for p in pages.values()}
    sheets: dict[str, list[str]] = {left: [], right: []}
    borrowed: dict[str, bool] = {left: False, right: False}  # a sheet of another discipline on this naming
    by_side: dict[str | None, list[dict]] = {left: [], right: [], None: []}
    places: set = set()
    for entry in group["members"]:
        for item in entry["evidence"]:
            page = by_place.get((item["documentId"], item["pageNumber"]))
            side = None
            if page is not None:
                label = page_label(page)
                side = _naming_side(page, item, left, right, mapping)
                if side is not None and label not in sheets[side]:
                    sheets[side].append(label)
                    borrowed[side] = borrowed[side] or _discipline(page) != side
            place = (item["documentId"], item["pageNumber"], item["quote"])
            if place not in places:
                places.add(place)
                by_side[side].append(item)
    evidence = [_public(e) for e in _pick_evidence([by_side[left], by_side[right], by_side[None]])]

    def listed(names: list[str]) -> str:
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

    def order(label: str) -> tuple:
        try:
            return (0, -float(label.split("/")[0]))
        except ValueError:
            return (1, label)

    pairs = sorted(mapping.items(), key=lambda kv: order(kv[0]))
    numbered = [f"{l} = {r}" for l, r in pairs if not l[:1].isalpha()]
    lettered = [f"{l} = {r}" for l, r in pairs if l[:1].isalpha()]
    parts = []
    if numbered:
        parts.append("numbered lines " + "; ".join(numbered[:14]) + ("; …" if len(numbered) > 14 else ""))
    if lettered:
        parts.append("lettered lines " + "; ".join(lettered[:14]) + ("; …" if len(lettered) > 14 else ""))
    word = " and ".join(w for w, items in (("numbered", numbered), ("lettered", lettered)) if items)
    def who(side: str) -> str:
        return f"the drawings using the {side} grid naming" if borrowed[side] else f"the {side} drawings"

    question = (
        f"{who(left)[0].upper()}{who(left)[1:]} ({listed(sheets[left])}) and {who(right)} "
        f"({listed(sheets[right])}) are drawn on the same grid lines, but {len(mapping)} of them are named "
        f"differently ({left} = {right}): {'. '.join(parts)}. Please confirm which grid naming governs for "
        "layout and coordination, and whether the other drawings will be reissued to match."
    )
    return Finding(
        check_type=CHECK_TYPE,
        # The dispute is the two disciplines' namings, not the lines one run
        # happened to see: a review compares the sheets it was given, the scan
        # every sheet, and with the lines in it each saw a "new" dispute.
        # There is at most one merged dispute per pair (`_merge_by_discipline`).
        fingerprint=fingerprint(CHECK_TYPE, "disciplines", left, right),
        confidence="high" if len(mapping) >= 3 else "medium",
        subject=f"Grid {word} lines named differently in the {left} and {right} drawings",
        question=question,
        evidence=evidence,
        facts={
            "sheets": sheets[left] + sheets[right],
            "axis": word,
            "renamedLines": (numbered + lettered)[:20],
            "sharedLines": max(e["shared"] for e in group["members"]),
        },
    )

