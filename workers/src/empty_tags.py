"""Check: a tag symbol on a plan with nothing written in it — no model.

Madison 7528 A-104 tags the masonry wall between offices 1003 and 1007 with an empty box,
where the same box on the other walls reads A005 or M002. A bidder asked for the wall
type; Addendum 3 gave it.

A CAD export draws a tag as a white mask with the outline on its edges. The shapes the
sheet itself uses for tags are learned (the same mask, at least MIN_TAGGED times, holding
one label with a digit), and a mask of that shape is an empty tag only when every edge of
it is drawn and nothing at all is drawn inside: the same white square also hides lines
behind a column or a fixture, with no outline.
shortcut: a tag drawn with no mask (AutoCAD blocks) is not read, add when a set needs it.
"""

from __future__ import annotations

import re
from collections import defaultdict

import fitz

CHECK = "empty_tag"
MIN_TAGGED = 8       # tags of this shape that do hold a label
MAX_SHARE = 0.1      # more empty ones than this, and the shape is not a tag
SIZE_PT = (10.0, 70.0)
EDGE_TOL_PT = 0.7
_LABEL = re.compile(r"(?=.*\d)[A-Z]{0,4}[-.]?\d{0,4}[A-Z]?(?:[-.]\d{1,3})?[A-Z]?")


def _edges(item) -> list[tuple]:
    """The straight edges of one path item, as (point, point) tuples."""
    if item[0] == "l":
        return [(tuple(item[1]), tuple(item[2]))]
    if item[0] == "re":
        x0, y0, x1, y1 = item[1]
        c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    elif item[0] == "qu":
        ul, ur, ll, lr = item[1]
        c = [tuple(ul), tuple(ur), tuple(lr), tuple(ll)]
    else:
        return []
    return list(zip(c, c[1:] + c[:1]))


def _inside(x: float, y: float, edges: list[tuple]) -> bool:
    """Even-odd rule: inside a slanted tag's outline, not merely its box."""
    hit = False
    for (x0, y0), (x1, y1) in edges:
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            hit = not hit
    return hit


def read_tags(drawings: list[dict], words: list[tuple]) -> list[tuple[fitz.Rect, list[str]]]:
    """(box, [labels its siblings hold]) for every empty tag, unrotated. `drawings`
    as page.get_cdrawings(), `words` as page.get_text("words"). Pure."""
    shapes: dict[tuple, dict] = defaultdict(dict)
    drawn = defaultdict(list)
    for d in drawings:
        x0, y0, x1, y1 = d["rect"]
        edges = [e for i in d["items"] for e in _edges(i)]
        if d["type"] in ("s", "fs"):
            for a, b in edges:
                if SIZE_PT[0] / 3 <= abs(a[0] - b[0]) + abs(a[1] - b[1]) <= 2 * SIZE_PT[1]:
                    drawn[round((a[0] + b[0]) / 2), round((a[1] + b[1]) / 2)].append((a, b))
        elif (d.get("fill") and min(d["fill"]) > 0.95 and 3 <= len(edges) <= 8 and len(d["items"]) <= 8
              and SIZE_PT[0] <= x1 - x0 <= SIZE_PT[1] and SIZE_PT[0] <= y1 - y0 <= SIZE_PT[1]):
            key = tuple(sorted((round(p[0] - x0), round(p[1] - y0)) for p, _ in edges))
            shapes[key].setdefault((round(x0), round(y0)), (fitz.Rect(x0, y0, x1, y1), edges))

    def outlined(edge) -> bool:
        (ax, ay), (bx, by) = edge
        mx, my = round((ax + bx) / 2), round((ay + by) / 2)
        same = lambda p, q: abs(p[0] - q[0]) <= EDGE_TOL_PT and abs(p[1] - q[1]) <= EDGE_TOL_PT
        return any((same(a, edge[0]) and same(b, edge[1])) or (same(a, edge[1]) and same(b, edge[0]))
                   for i in (-1, 0, 1) for j in (-1, 0, 1) for a, b in drawn.get((mx + i, my + j), ()))

    at = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2, w[4]) for w in words]
    out = []
    for masks in shapes.values():
        if len(masks) <= MIN_TAGGED:
            continue
        labels, blank = [], []
        for box, edges in masks.values():
            held = [t for x, y, t in at if box.x0 <= x <= box.x1 and box.y0 <= y <= box.y1 and _inside(x, y, edges)]
            if not held:
                blank.append((box, edges))
            elif len(held) == 1 and _LABEL.fullmatch(held[0].upper()):
                labels.append(held[0])
        if len(labels) < MIN_TAGGED:
            continue
        empty = [box for box, edges in blank if all(map(outlined, edges))]
        if len(empty) <= MAX_SHARE * len(labels):
            out += [(box, labels) for box in empty]
    return out


def _nothing_in(page, box: fitz.Rect) -> bool:
    """Whether the picture is blank inside the box (a label drawn as lines is a label)."""
    inner = (box + (2, 2, -2, -2)) * page.rotation_matrix
    pix = page.get_pixmap(matrix=fitz.Matrix(3, 3), clip=inner.normalize(), colorspace=fitz.csGRAY)
    return min(pix.samples) > 240


def findings(pages, chunks, open_page) -> tuple[list, list[str]]:
    """empty_tag findings, one per sheet, on architectural and structural plans."""
    import grid
    import tag_lengths
    from rfi_checks import MAX_EVIDENCE, Finding, fingerprint, page_label

    types = [c.text.upper() for c in chunks if re.search(r"\b(?:WALL|PARTITION)\s+TYPE", c.text, re.I)]
    out = []
    for row in pages:
        if (row.discipline not in ("architectural", "structural") or not row.sheet_number
                or row.sheet_kind not in ("plan", "enlarged_plan")):
            continue
        page = open_page(row.document_id, row.page_number)
        if page is None:
            continue
        empty = [(b, labels) for b, labels in read_tags(page.get_cdrawings(), page.get_text("words")) if _nothing_in(page, b)]
        if not empty:
            continue
        labels = sorted({t for _, ls in empty for t in ls})
        wall = any(re.search(rf"\b(?:WALL|PARTITION)\s+TYPES?\s+{re.escape(t)}\b", text) for t in labels for text in types)
        kind = "wall tag" if wall else "tag"
        columns, rows, _ = grid.page_grid_with_bubbles(page)
        words = [(fitz.Rect(w[:4]) * page.rotation_matrix, w[4]) for w in page.get_text("words")]
        places, evidence = [], []
        for box, _ in empty[:MAX_EVIDENCE]:
            shown = box * page.rotation_matrix
            at = ((shown.x0 + shown.x1) / 2, (shown.y0 + shown.y1) / 2)
            rooms = sorted((abs((r.x0 + r.x1) / 2 - at[0]) + abs((r.y0 + r.y1) / 2 - at[1]), t)
                           for r, t in words if re.fullmatch(r"\d{3,4}[A-Z]?", t))
            near = list(dict.fromkeys(t for d, t in rooms if d <= 150))[:2]
            grid_at = tag_lengths.near_grid(at, columns, rows)
            places.append(" and ".join(near) and f"near {' and '.join(near)}" or (grid_at and f"near grid {grid_at}") or "on the plan")
            evidence.append({"documentId": row.document_id, "pageNumber": row.page_number,
                             "combinedPageNumber": row.combined_page_number, "sheetNumber": row.sheet_number,
                             "bbox": {"x": round(box.x0, 2), "y": round(box.y0, 2), "width": round(box.width, 2), "height": round(box.height, 2)},
                             "chunkId": None, "quote": f"empty {kind} {places[-1]}", "role": "finding"})
        n = len(empty)
        out.append(Finding(
            check_type=CHECK,
            fingerprint=fingerprint(CHECK, row.sheet_number, *sorted(f"{round(b.x0 / 20)},{round(b.y0 / 20)}" for b, _ in empty)),
            confidence="high",
            subject=f"Empty {kind}{'s' if n > 1 else ''} on {page_label(row)} {places[0]}"[:120],
            question=(f"{page_label(row)} draws {'a' if n == 1 else n} {kind}{'s' if n > 1 else ''} with nothing in {'it' if n == 1 else 'them'} "
                      f"({'; '.join(dict.fromkeys(places))}). The same symbol elsewhere on the sheet reads {', '.join(labels[:4])}. "
                      f"Please give the {'wall type' if wall else 'type'} that belongs there."),
            evidence=evidence,
            facts={"sheet": row.sheet_number, "places": places, "labels": labels[:8]},
        ))
    return out, []
