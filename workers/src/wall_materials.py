"""A foundation plan that cuts a CMU-wall section and a concrete-wall section
through walls it draws the same way, read off the plan's drawing, no model.

Warner Park (Madison 9502) bidder Q26/Q27: S200 cuts 7/S800 "TYP REINF'D CMU
WALL" through walls drawn exactly like the one 1/S800 "CONCRETE FROST WALL"
cuts — same thickness, nothing drawn inside, on footings, with a top-of-wall
elevation — so the bidders could not tell which the walls are. (The answer:
concrete up to the floor, CMU above.)

A section's material is its TITLE, read from the project map
(`detail_map.ensure`): a title ending in WALL that names CMU/masonry or
concrete, never both. Walls are `section_cuts.read_runs`; a symbol cuts the run
nearest it within NEAR_FT. Each run's drawn thickness is measured on the
rendered page between the two lines nearest its centre line, so a hatched wall
(lines inside) measures thin and never matches a plain one. Only on a
foundation plan, only when a CMU cut and a concrete cut land on walls within
SAME_IN of each other. A plan drawing its CMU walls differently (hatching, a
different thickness) is silent; one drawing every wall alike is not wrong when
its sections agree, so a single material is silent too.
"""

from __future__ import annotations

import math
import re
import statistics

import fitz

import section_cuts as sc

CMU = re.compile(r"\b(CMU|MASONRY|BLOCK)\b")
CONCRETE = re.compile(r"\b(CONCRETE|CONC\.?|CIP|CAST[- ]IN[- ]PLACE)\b")
# A section OF a wall: WALL ends the title or is followed by where ("CMU WALL AT DOCK"), never by
# what the detail is about ("CMU WALL REINFORCEMENT AT OPENINGS", "CONCRETE WALL JOINTS").
WALL = re.compile(r"\bWALLS?\s*(?:$|@|\bAT\b|-|\()")
NEAR_FT = 8.0
SAME_IN = 2.0       # two walls drawn this close in thickness are drawn alike
SAMPLES = 9
PAD_FT = 3.0


def material(title: str | None) -> str | None:
    """'CMU', 'concrete' or None for a detail title. Pure."""
    t = (title or "").upper()
    if not WALL.search(t):
        return None
    cmu, concrete = CMU.search(t), CONCRETE.search(t)
    if cmu and concrete:
        return None
    return "CMU" if cmu else "concrete" if concrete else None


def drawn_inches(img, run: sc.Seg, ppf: float) -> float | None:
    """The run's drawn thickness in inches: median distance between the
    middles of the lines nearest its centre line on each side, over SAMPLES points along it
    (a point whose centre is dark sits on a crossing line and is skipped).
    `img` is the page at section_cuts.ZOOM. Pure over its inputs."""
    (x0, y0), (x1, y1) = run
    length = math.dist(*run)
    if not length:
        return None
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    nx, ny = -uy, ux
    reach = int((sc.MAX_WALL_IN / 2 + 2) / 12 * ppf * sc.ZOOM)
    h, w = img.shape
    widths = []
    for k in range(SAMPLES):
        t = length * (0.1 + 0.8 * k / (SAMPLES - 1))
        cx, cy = (x0 + ux * t) * sc.ZOOM, (y0 + uy * t) * sc.ZOOM

        def dark(i):
            x, y = int(round(cx + nx * i)), int(round(cy + ny * i))
            return 0 <= x < w and 0 <= y < h and img[y, x] < 128

        if dark(0):
            continue
        lo, hi = _line_centre(dark, -1, reach), _line_centre(dark, 1, reach)
        if lo and hi:
            widths.append((lo + hi) / sc.ZOOM / ppf * 12)
    return statistics.median(widths) if widths else None


def _line_centre(dark, step: int, reach: int) -> float | None:
    """Distance from the centre line to the middle of the first line met going
    `step` ways: line centres, so a heavier or anti-aliased line does not
    change the measure."""
    first = next((i for i in range(1, reach + 1) if dark(step * i)), None)
    if first is None:
        return None
    last = first
    while last < first + reach and dark(step * (last + 1)):
        last += 1
    return (first + last) / 2


def cut_run(symbol: tuple[float, float], runs: list[sc.Seg], ppf: float) -> sc.Seg | None:
    """The run nearest the symbol, within NEAR_FT. Pure."""
    best = None
    for r in runs:
        length = math.dist(*r)
        t, off = sc._along(symbol, r)
        d = math.hypot(max(0.0, -t, t - length), off)
        if d <= NEAR_FT * ppf and (best is None or d < best[0]):
            best = (d, r)
    return best[1] if best else None


def conflicts(cuts: list[dict]) -> list[tuple[dict, list[dict]]]:
    """(concrete cut, the CMU cuts drawn alike) per concrete detail. `cuts`:
    {ref, title, material, inches, ...}. Pure."""
    concrete = [c for c in cuts if c["material"] == "concrete" and c["inches"]]
    cmu = [c for c in cuts if c["material"] == "CMU" and c["inches"]]
    out, seen = [], set()
    for k in concrete:
        if k["ref"] in seen:
            continue
        alike = [c for c in cmu if abs(c["inches"] - k["inches"]) <= SAME_IN]
        if alike:
            seen.add(k["ref"])
            out.append((k, alike))
    return out


def on_page(page, links: list[dict], titles: dict[tuple[str, str], str]) -> tuple[list[dict], str | None]:
    """The plan's material cuts with their walls: [{ref, title, material,
    inches, run, rect}] in display space, and a note. `links`: the plan's
    detail_map links; `titles`: (sheet, detail) → title."""
    import callouts
    import plan_match

    cuts = []
    for link in links:
        title = titles.get((link["sheet"].upper(), link["detail"]))
        m = material(title)
        if m:
            cuts.append({"ref": f"{link['detail']}/{link['sheet']}", "title": title, "material": m,
                         "rect": link["bbox"]})
    if {c["material"] for c in cuts} != {"CMU", "concrete"}:
        return [], None
    scales = plan_match.page_scales(page)
    if not scales:
        return [], "no drawing scale printed"
    ppf = min(scales)
    img = sc.render(page)
    words = callouts.display_words(page)
    ends = sc.existing_ends(words, sc.leader_lines(page))
    runs = [r for r in sc.read_runs(page, ppf, img) if not sc.existing(r, words, ppf, ends)]
    out = []
    for c in cuts:
        x0, y0, x1, y1 = c["rect"]
        run = cut_run(((x0 + x1) / 2, (y0 + y1) / 2), runs, ppf)
        if run:
            out.append({**c, "run": run, "inches": drawn_inches(img, run, ppf), "ppf": ppf})
    return out, None


def findings(pages, chunks, open_page, every=None) -> tuple[list, list[str]]:
    """wall_material_conflict findings: one per foundation plan and concrete
    detail. `every`: where the cut sections' sheets are looked up. (findings, notes)."""
    import detail_map
    import pier_caps
    from rfi_checks import Finding, fingerprint, page_label

    every = every or pages
    plans = [r for r in pages if r.sheet_kind in (None, "plan", "other")]
    if not plans:
        return [], []
    entries = detail_map.ensure(plans, open_page)
    pointed = {l["sheet"].upper() for r in plans for l in (entries.get((r.document_id, r.page_number)) or {}).get("links") or []}
    targets = [r for r in every if r.sheet_number and r.sheet_number.upper() in pointed]
    entries.update(detail_map.ensure([r for r in targets if (r.document_id, r.page_number) not in entries], open_page))
    titles = {(r.sheet_number.upper(), n): t for r in targets
              for n, t in ((entries.get((r.document_id, r.page_number)) or {}).get("details") or {}).items()}
    out, notes = [], []
    for row in plans:
        links = (entries.get((row.document_id, row.page_number)) or {}).get("links") or []
        mats = {material(titles.get((l["sheet"].upper(), l["detail"]))) for l in links}
        if not {"CMU", "concrete"} <= mats:
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None or not pier_caps.is_foundation(row.region_text, page):
            continue
        label = page_label(row)
        try:
            cuts, note = on_page(page, links, titles)
        except Exception as exc:  # a picture that will not render is a note, never a failed scan
            cuts, note = [], f"could not read the walls ({type(exc).__name__})"
        if note:
            notes.append(f"Wall materials on {label}: {note}")
        to_stored = page.derotation_matrix
        for k, alike in conflicts(cuts):
            refs = sorted({c["ref"] for c in alike})
            cmu_titles = sorted({c["title"] for c in alike})
            inches = round(k["inches"])
            evidence = []
            for c in alike[:4] + [k]:
                pad = PAD_FT * c["ppf"]
                # Points, not Rect unions: a level run is a zero-height Rect and `|` drops empty ones.
                sym = fitz.Rect(c["rect"]) * to_stored
                pts = [fitz.Point(q) * to_stored for q in c["run"]] + [sym.tl, sym.br]
                r = fitz.Rect(min(q.x for q in pts), min(q.y for q in pts), max(q.x for q in pts), max(q.y for q in pts))
                evidence.append({
                    "documentId": row.document_id, "pageNumber": row.page_number,
                    "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
                    "bbox": {"x": round(r.x0 - pad, 2), "y": round(r.y0 - pad, 2),
                             "width": round(r.width + 2 * pad, 2), "height": round(r.height + 2 * pad, 2)},
                    "chunkId": None, "quote": f"{c['ref']} {c['title']}",
                    "role": "finding" if c is not k else "context",
                })
            cmu_refs = " and ".join(refs)
            out.append(Finding(
                check_type="wall_material_conflict",
                fingerprint=fingerprint("wall_material_conflict", row.document_id, str(row.page_number),
                                        k["ref"], *refs),
                confidence="low",
                subject=f"CMU section {cmu_refs} cut through concrete-looking walls on {label}"[:120],
                question=(f"On {label}, section {cmu_refs} ({'; '.join(cmu_titles)}) is cut through walls drawn the "
                          f"same as the wall section {k['ref']} ({k['title']}) is cut through: about {inches}\" "
                          f"thick, with nothing drawn inside to tell them apart. Are the walls at the {cmu_refs} cuts "
                          f"CMU or concrete, and if both, at what height does the concrete stop?"),
                evidence=evidence,
                facts={"sheet": row.sheet_number, "cmu": refs, "concrete": k["ref"], "inches": inches},
            ))
    return out, notes
