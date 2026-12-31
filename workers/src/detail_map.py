"""The project map: each sheet's detail titles and the section/detail symbols it
prints, read off the PDF by code and saved on the page — and the check it makes
possible, a symbol pointing at a detail its sheet does not have.

Leland S4.10 prints "T.O.C. SEE 24/S4.02"; S4.02 titles details 6, 11, 21 and
26 and has no detail 24. `dangling_reference` cannot see it (S4.02 IS in the
set), and a review read the note as an answer. Measured over all 648 Leland +
UT Law pages before this shipped: 2 such references on Leland (24/S4.02 and
"SEE 0/S4.00"), 1 on UT Law.

The same map answers a second question: a note that names what it wants and
points at a detail about something else ("THICKENED STAIR FOOTING PER 5/S3002-1",
9361 garage, where 5/S3002-1 is BASEMENT WALL SECTION and the stair footing is
5/S3003-1). See `wrong_details`.

A page is read once per MAP_VERSION and cached on `pages.detailMap`, because
reading a sheet's titles and symbols is ~1 s a page and every scan needs it.

The check trusts a sheet's titles only when it read at least MIN_TITLED of them,
and stays quiet when the number is printed on that sheet as large as its other
detail numbers — then the title is there and the reader missed it. Both guards
trade recall for precision: a missed finding is found the normal way.
"""

from __future__ import annotations

import json
import logging
import re
import statistics
from collections import Counter

log = logging.getLogger("worker.detail_map")

MAP_VERSION = 5
# Fewer titles read than this and the sheet's titles are not known well enough
# to say one is missing.
MIN_TITLED = 3
# A number printed at least this share of the sheet's detail-number size is a
# detail whose title the reader missed, not a missing detail.
LARGE_SHARE = 0.6
PAD_PT = 6.0
_NUMBER = re.compile(r"^\d{1,3}[A-Z]?$")


# A note pointing at a detail, and where its sentence ends or its keynote number is.
_POINTER = re.compile(r"\b(?:PER|SEE|REFER TO|REF|REFERENCE)\s+(?:TYP(?:ICAL)?\s+)?(?:DETAIL|SECTION)?\s*"
                      r"(\d{1,3}[A-Z]?)\s*/\s*([A-Z]{1,3}-?\d[A-Z0-9.-]*)")
_NOTE_START = re.compile(r"\.\s|;|(?:^|\s)\d{1,2}\.?\s(?=[A-Z])")
# Words that do not say what a detail is about.
_NOT_A_SUBJECT = set(
    "THE AND FOR WITH PER SEE REFER ALL ARE FROM TYPICAL TYP PROVIDE DETAIL SECTION SHOWN NOTE PLAN THIS THAT NOT INTO "
    "REQUIRED REQ EACH ADDITIONAL INFORMATION DRAWING SHEET SIM SIMILAR NEW EXISTING LOCATION REQUIREMENT CONNECT "
    "CONNECTION SCALE".split())


def own_titles(lines, sheet: str | None) -> dict[str, str]:
    """number → title where a detail is titled by its own bubble, the number over
    THIS sheet's number with the title to its right and no scale line under it
    (9361: "5" over "S3003-1", STEEL STAIR FOOTING / FOUNDATION). Pure over
    `review_aids._display_lines`.

    shortcut: a page read before its sheet number was known gets none until MAP_VERSION moves."""
    import review_aids

    out = {}
    level = [(t.strip(), r) for t, r, vertical in lines if not vertical]
    for text, own in level:
        if not sheet or text.upper() != sheet.upper():
            continue
        h, cx = own.y1 - own.y0, (own.x0 + own.x1) / 2
        number = next(((t, r) for t, r in level if _NUMBER.match(t) and abs((r.x0 + r.x1) / 2 - cx) <= (own.x1 - own.x0) / 2
                       and -0.5 * h <= own.y0 - r.y1 <= 2 * h), None)
        if number is None:
            continue
        title = [(r.y0, r.x0, t) for t, r in level if re.search(r"[A-Za-z]{3,}", t) and not review_aids._SCALE.match(t)
                 and 0 <= r.x0 - own.x1 <= 5 * h and r.y0 < own.y0 + 0.3 * h and r.y1 > number[1].y0 - 1.5 * h]
        if title:
            out[number[0]] = " ".join(t for _, _, t in sorted(title))
    return out


def notes_of(text: str) -> list[tuple[str, str, str]]:
    """(detail, sheet, what the note is about) for every note in a text block that
    points at a detail: its own sentence, and what a FOR after the pointer names. Pure."""
    text = re.sub(r"\s+", " ", text.upper())
    out = []
    for m in _POINTER.finditer(text):
        after = re.match(r"\s*FOR\b[^.;,]*", text[m.end():])
        about = _NOTE_START.split(text[: m.start()])[-1] + (after.group() if after else "")
        out.append((m.group(1), m.group(2).rstrip(".-"), about.strip(" ,-")))
    return out


def subject(text: str) -> set[str]:
    """The words that say what a note or a title is about. Pure."""
    text = re.sub(r"(?<=\b\w) (?=\w\b)", "", text.upper())  # a title printed letter by letter
    return {w.rstrip("S") for w in re.findall(r"[A-Z]{3,}", text)} - _NOT_A_SUBJECT


def reading_order(lines: list[dict]) -> list[dict]:
    """A text block's lines from the top down. Some CAD exports store them bottom up (Madison 8595
    S102S), where "PER 9/S301", the end of note 3, followed note 4's words. Pure."""
    if not lines:
        return []
    c, s = lines[0]["dir"]
    spot = [(-s * (x0 + x1) / 2 + c * (y0 + y1) / 2, c * x0 + s * y0) for x0, y0, x1, y1 in (ln["bbox"] for ln in lines)]
    down = [d for d, _ in spot]
    if any(ln["dir"] != lines[0]["dir"] for ln in lines) or down != sorted(down, reverse=True):
        return lines  # not simply upside down: the stored order stands
    return [ln for _, ln in sorted(zip(spot, lines), key=lambda p: (round(p[0][0], 1), p[0][1]))]


def read_page(page, sheet: str | None = None) -> dict:
    """The map entry of one fitz page: titled details, symbols, the largest
    size each detail-number-shaped token is printed at, and the notes that say
    what they are about before pointing at a detail."""
    import callouts
    import review_aids

    lines = review_aids._display_lines(page)
    details = own_titles(lines, sheet) | {n: t for n, t, _ in review_aids.detail_titles(lines) if n}
    printed: dict[str, float] = {}
    notes = []
    for block in page.get_text("dict")["blocks"]:
        said = "\n".join("".join(s["text"] for s in line["spans"]) for line in reading_order(block.get("lines", [])))
        notes += [{"detail": d, "sheet": s, "about": about, "bbox": [round(v, 2) for v in block["bbox"]]}
                  for d, s, about in notes_of(said) if len(subject(about)) >= 2]
        for line in block.get("lines", []):
            sizes = [(span["text"], span["size"]) for span in line["spans"]]
            if len(sizes) > 1:  # "1" and "9" kerned apart are one number (VA San Diego AE552's detail 19)
                sizes.append(("".join(t for t, _ in sizes), min(z for _, z in sizes)))
            for text, size in sizes:
                token = text.strip().upper()
                if _NUMBER.match(token):
                    printed[token] = max(printed.get(token, 0.0), round(size, 2))
    links = [{"detail": c["detail"], "sheet": c["sheet"], "bbox": [round(v, 2) for v in c["rect"]]}
             for c in callouts.any_callouts(callouts.display_words(page))]
    return {"details": details, "links": links, "printed": printed, "notes": notes}


def ensure(rows, open_page, progress=None, read=True) -> dict[tuple[str, int], dict]:
    """The map entry of every page in `rows` (rfi_checks.Page), reading and
    saving the pages not yet read at MAP_VERSION. Keyed (documentId, page).
    `read=False` returns only the stored entries and opens nothing."""
    import db

    ids = [r.id for r in rows]
    with db.connect() as conn:
        stored = {pid: (m, v) for pid, m, v in conn.execute(
            'SELECT id, "detailMap", "detailMapVersion" FROM pages WHERE id = ANY(%s)', (ids,)).fetchall()}
    out, todo = {}, []
    for r in rows:
        m, v = stored.get(r.id, (None, None))
        if v == MAP_VERSION and m is not None:
            out[(r.document_id, r.page_number)] = json.loads(m) if isinstance(m, str) else m
        else:
            todo.append(r)
    if not read:
        return out
    for i, r in enumerate(todo, 1):
        entry = {"details": {}, "links": [], "printed": {}}
        try:
            page = open_page(r.document_id, r.page_number)
            if page is not None:
                entry = read_page(page, r.sheet_number)
        except Exception as exc:  # an unreadable page has no map entry worth trusting; read it again next time
            log.warning("detail map: could not read page %s: %s", r.id[:8], exc)
            out[(r.document_id, r.page_number)] = entry
            continue
        with db.connect() as conn:
            conn.execute('UPDATE pages SET "detailMap" = %s::jsonb, "detailMapVersion" = %s WHERE id = %s',
                         (json.dumps(entry), MAP_VERSION, r.id))
        out[(r.document_id, r.page_number)] = entry
        if progress:
            progress(i, len(todo))
    return out


def missing_details(sources, targets) -> list[dict]:
    """Symbols pointing at a detail their sheet does not have. Pure.

    `sources`: (page, entry) whose symbols are checked; `targets`: (page, entry)
    for every sheet a symbol may point at. Returns one dict per (sheet, detail)
    with the referring places."""
    by_sheet: dict[str, dict] = {}
    for page, entry in targets:
        if not page.sheet_number:
            continue
        t = by_sheet.setdefault(page.sheet_number.upper(), {"page": page, "details": {}, "printed": {}})
        t["details"].update({_key(k): v for k, v in (entry.get("details") or {}).items()})
        for k, v in (entry.get("printed") or {}).items():
            t["printed"][_key(k)] = max(t["printed"].get(_key(k), 0.0), v)
    cuts = {((page.sheet_number or "").upper(), link["sheet"].upper(), _key(link["detail"]))
            for page, entry in targets for link in entry.get("links") or []}
    # The building's number over the sheet number in the title block ("204" over "S301") reads as a
    # symbol on every sheet; three sheets missing one same number of their own is that (VA Lexington).
    stamped = Counter(num for a, b, num in cuts if a == b and num not in by_sheet.get(a, {"details": {}})["details"])
    found: dict[tuple[str, str], dict] = {}
    for page, entry in sources:
        own = {_key(k) for k in entry.get("details") or {}}
        for link in entry.get("links") or []:
            # "208V" or "100A" over E-501 is a rating, not a detail.
            if re.fullmatch(r"\d{3}[A-Z]", link["detail"]):
                continue
            num, sheet = _key(link["detail"]), link["sheet"].upper()
            t = by_sheet.get(sheet)
            if sheet == (page.sheet_number or "").upper() and stamped[num] >= 3:
                continue
            # A sheet not in the set is dangling_reference's finding.
            if t is None or len(t["details"]) < MIN_TITLED or num in t["details"]:
                continue
            # "21B" where the sheet titles 21: view B of it, labelled in small print ("B. DOOR HEAD").
            if num[-1].isalpha() and num[:-1] in t["details"]:
                continue
            # Its own title bubble, naming the sheet it is CUT on ("4" over "S1.2" on S1.3, whose detail 4
            # S1.2 calls out as 4/S1.3: Wake County's Lake Myra boardwalk).
            if num in own and (sheet, (page.sheet_number or "").upper(), num) in cuts:
                continue
            sizes = [t["printed"][n] for n in t["details"] if n in t["printed"]]
            if not sizes or t["printed"].get(num, 0.0) >= LARGE_SHARE * statistics.median(sizes):
                continue
            f = found.setdefault((sheet, num), {"sheet": sheet, "detail": num, "target": t["page"],
                                                "details": sorted(t["details"], key=_order), "places": []})
            f["places"].append((page, link["bbox"]))
    return list(found.values())


def wrong_details(sources, targets) -> list[dict]:
    """Notes pointing at a detail that is about something else. Pure.

    Both sides must say what they are about (two subject words each) and share
    none, and another detail of the set must carry at least two and more than
    half of the note's words: the one the note most likely means. Without that
    last rule 8027's "BRACING OF NON-STRUCTURAL MASONRY PARTITION" at 5/S401
    WALL AT STEEL DECK is reported, and that detail is the bracing."""
    titled = {}
    for page, entry in targets:
        for k, t in (entry.get("details") or {}).items():
            titled.setdefault(((page.sheet_number or "").upper(), _key(k)), (page, t))
    found: dict[tuple, dict] = {}
    for page, entry in sources:
        for note in entry.get("notes") or []:
            at = (note["sheet"], _key(note["detail"]))
            if at not in titled:
                continue
            want, title = subject(note["about"]), titled[at][1]
            if len(subject(title)) < 2 or any(w in re.sub(r"[^A-Z]", "", title.upper()) for w in want):
                continue
            meant = [(k, t) for k, (_, t) in titled.items()
                     if k[0] and k != at and len(want & subject(t)) >= 2 and 2 * len(want & subject(t)) > len(want)]
            if not meant:
                continue
            f = found.setdefault((*at, note["about"]), {"sheet": at[0], "detail": at[1], "about": note["about"], "title": title,
                                                       "target": titled[at][0], "meant": meant, "places": []})
            f["places"].append((page, note["bbox"]))
    return list(found.values())


def covers(wrong: dict, page) -> bool:
    """The detail's own notes carry the words its title lacks: Gatesville's "DOWEL FOOTING INTO
    EXISTING FOUNDATION" at 5/SZ-02 FLATWORK AT EXTERIOR DOORS, which draws a dowel into an
    existing foundation."""
    import fitz
    import pilaster_width

    lines = pilaster_width._display_lines(page)
    area = pilaster_width.cell(wrong["detail"], lines, page.rect)
    if area is None:
        return False
    drawn = " ".join(t for t, r, *_ in lines if area.contains(fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)))
    want = subject(wrong["about"])
    shared = want & subject(drawn)
    return len(shared) >= 2 and 2 * len(shared) > len(want)


# Details that apply everywhere are rarely pointed to, and that is not a gap.
_APPLIES_EVERYWHERE = re.compile(r"\bTYP|\bPLANS?\b|\bELEV|DIAGRAM|SCHEDULE|\bTYPES\b|RISER")
# Under this share of a sheet's details pointed to, the set does not call out
# that sheet's details at all (or the reader misses its symbols): nothing to say.
POINTED_SHARE = 0.5


def unpointed(sheet: str, entry: dict, entries) -> list[tuple[str, str]]:
    """(number, title) of the titled details on `sheet` that no symbol in
    `entries` (every map entry of the project) points to. Pure.

    A HINT, never a finding: on Madison 9358 it names S8.10's details 1 and 2
    (bidder Q5: where do they apply?) and on other sets about one sheet in
    four it names is a detail the reader's bubble styles miss."""
    details = entry.get("details") or {}
    if not sheet or len(details) < MIN_TITLED:
        return []
    pointed = {_key(l["detail"]) for e in entries for l in (e.get("links") or []) if l["sheet"].upper() == sheet.upper()}
    hit = [k for k in details if _key(k) in pointed]
    if len(hit) < POINTED_SHARE * len(details):
        return []
    return [(k, t) for k, t in sorted(details.items(), key=lambda kv: _order(kv[0]))
            if k not in hit and not _APPLIES_EVERYWHERE.search(t.upper())]


def unpointed_hint(sheet: str, entry: dict, entries) -> str | None:
    found = unpointed(sheet, entry, entries)
    if not found:
        return None
    listed = "; ".join(f"{k}/{sheet} \"{t}\"" for k, t in found)
    return (f"Measured by the app on {sheet}: no detail or section symbol found anywhere in the set points to "
            f"{listed}, while the set does point to its other details. If one is about this element, the "
            "question is WHERE it applies. "
            "The app can miss some symbol styles, so look for a reference on the plans before treating this as a problem.")


# A detail numbered by where it sits on the sheet ("A4": row A, column 4), titled in letters its own size beside it.
_ZONE = re.compile(r"[A-K]\d{1,2}")
_ZONE_MIN_PT = 14.0  # smaller is a room tag or a mark, not a detail's number


def zone_titles(lines) -> dict[str, str]:
    """number → title for details numbered by sheet zone (navy-tower A-541: "A4" METAL PAN STAIR
    LANDING ANCHOR AT WALL), which carry no scale line `detail_titles` could go by. Pure over
    `review_aids._display_lines`. Used by the hint below only: no finding rests on these."""
    out = {}
    level = [(t.strip(), r) for t, r, vertical in lines if not vertical]
    for number, box in level:
        h = box.y1 - box.y0
        if h < _ZONE_MIN_PT or not _ZONE.fullmatch(number):
            continue
        beside = [(r.x0, t) for t, r in level if re.search(r"[A-Za-z]{3,}", t) and t.upper() != "SIM"
                  and 0 <= r.x0 - box.x1 <= 2.5 * h and r.y0 < box.y1 and r.y1 > box.y0 - 0.5 * h
                  and abs((r.y1 - r.y0) - h) <= 0.2 * h]
        if beside:
            out[number] = min(beside)[1]
    return out if len(out) >= MIN_TITLED else {}


def called_from(texts, sheet: str) -> dict[str, list[str]]:
    """detail number → the other sheets whose stored text prints it right before `sheet`
    ("A2 / Sim / A-541"). `texts`: (sheet number, page text). Pure."""
    symbol = re.compile(r"(?<![\w.-])([A-K]\d{1,2}|\d{1,3}[A-Z]?)\s*/?\s*(?:SIM\.?|TYP\.?)?\s*"
                        + re.escape(sheet) + r"(?!-?\w|\.\d)", re.I)
    out: dict[str, list[str]] = {}
    for other, text in texts:
        if not other or other.upper() == sheet.upper():
            continue
        for n in {_key(m) for m in symbol.findall(text or "")}:
            out.setdefault(n, []).append(other)
    return out


def names_element(title: str, alternatives) -> bool:
    """Whether a detail's title is about the element: two of an alternative's words, or its only one.
    "METAL PAN STAIR TOP" is about "Concrete-filled metal pan stairs". Pure."""
    words = {re.sub(r"(?<!S)S$", "", w) for w in re.findall(r"[A-Z]{3,}", title.upper())}
    return any(len(set(a) & words) >= min(2, len(set(a))) for a in alternatives)


def element_callers(sheet: str, details: dict, alternatives, texts) -> dict[str, list[str]]:
    """detail on `sheet` TITLED for the element → the sheets that call it out. Pure."""
    used = called_from(texts, sheet)
    return {k: sorted(set(used.get(_key(k), []))) for k, t in details.items()
            if names_element(t, alternatives) and not _APPLIES_EVERYWHERE.search(t.upper())}


def use_hint(sheet: str, details: dict, alternatives, texts, picked) -> tuple[str, list[str]] | None:
    """(hint, silent sheets): where the details on `sheet` about the reviewed element are called out, and which of the
    sheets the person PICKED call out none of them. Navy-tower bidder Q25: A-541's metal pan stair
    details are called out on A-403 and never on A-424, the tower's own stair section. Said only
    when some sheet does call one out (so the set uses callouts for them) and a picked one does not. A
    hint, never a finding. Pure."""
    where = element_callers(sheet, details, alternatives, texts)
    mine = {k: details[k] for k in where}
    callers = {s.upper() for sheets in where.values() for s in sheets}
    silent = [p for p in picked if p.upper() != sheet.upper() and p.upper() not in callers]
    if not callers or not silent:
        return None
    listed = "; ".join(f"{k}/{sheet} \"{mine[k]}\": {'called out on ' + ', '.join(where[k][:6]) if where[k] else 'no callout found'}"
                       for k in sorted(mine, key=_order))
    return (f"Measured by the app from the text of every sheet, details about this element on {sheet}: {listed}. "
            f"No callout to any of them was found on {', '.join(silent)}. If one of those sheets draws this element, the "
            "question is WHICH of these details applies there, unless another detail it points to shows the same construction. If you "
            "record it, cite that sheet's own evidence and the detail's, not only this note. The app can miss a callout drawn as lines, so look "
            "at the sheet before treating this as a problem."), silent


def _key(n: str) -> str:
    """'01' and '1' are one detail: a callout may pad the number its title does not."""
    n = n.upper()
    return n.lstrip("0") or "0"


def _order(n: str):
    digits = re.match(r"\d+", n)
    return (int(digits.group()) if digits else 0, n)


def findings(pages, chunks, open_page, every=None, progress=None) -> tuple[list, list[str]]:
    """missing_detail findings for the symbols and notes on `pages`; `every` is where
    their target sheets are looked up (a review's symbols may point at a sheet
    it did not pick). (findings, notes)."""
    from rfi_checks import MAX_EVIDENCE, Finding, fingerprint, page_label

    every = every or pages
    # Only the sheets a symbol on `pages` points at can be looked up, so only those are read: a review
    # of 40 sheets in a 351-sheet set read all 351 on its first run (~1-3 s a sheet, ~22 minutes on one
    # PC, silent) to answer a question about the 40 and the handful their symbols name.
    entries = ensure({p.id: p for p in pages}.values(), open_page, progress)
    pointed = {at["sheet"].upper() for p in pages for kind in ("links", "notes")
               for at in (entries.get((p.document_id, p.page_number)) or {}).get(kind) or []}
    targets = [p for p in every if p.sheet_number and p.sheet_number.upper() in pointed]
    entries.update(ensure({p.id: p for p in targets if (p.document_id, p.page_number) not in entries}.values(),
                          open_page, progress))
    # The detail a note MEANT can be on any sheet: looked up only on sheets already in the map.
    entries = ensure({p.id: p for p in every}.values(), open_page, read=False) | entries
    every = [p for p in every if (p.document_id, p.page_number) in entries]
    entry = lambda p: entries.get((p.document_id, p.page_number), {})
    out = []
    for m in missing_details([(p, entry(p)) for p in pages], [(p, entry(p)) for p in every]):
        ref = f"{m['detail']}/{m['sheet']}"
        from_sheets = sorted({page_label(p) for p, _ in m["places"]})
        evidence = []
        for p, (x0, y0, x1, y1) in m["places"][:MAX_EVIDENCE - 1]:
            evidence.append({
                "documentId": p.document_id, "pageNumber": p.page_number,
                "combinedPageNumber": p.combined_page_number, "sheetNumber": p.sheet_number,
                "bbox": {"x": round(x0 - PAD_PT, 2), "y": round(y0 - PAD_PT, 2),
                         "width": round(x1 - x0 + 2 * PAD_PT, 2), "height": round(y1 - y0 + 2 * PAD_PT, 2)},
                "chunkId": None, "quote": ref, "role": "finding",
            })
        t = m["target"]
        listed = ", ".join(m["details"][:12]) + ("…" if len(m["details"]) > 12 else "")
        # The sheet itself, unhighlighted: what is MISSING from it has no box.
        evidence.append({
            "documentId": t.document_id, "pageNumber": t.page_number,
            "combinedPageNumber": t.combined_page_number, "sheetNumber": t.sheet_number,
            "bbox": None,
            "chunkId": None, "quote": f"{m['sheet']}: details {listed}", "role": "context",
        })
        many = len(from_sheets) > 1
        out.append(Finding(
            check_type="missing_detail",
            fingerprint=fingerprint("missing_detail", m["sheet"], m["detail"]),
            confidence="medium",
            subject=f"Detail {ref} referenced but not on {m['sheet']}"[:120],
            question=(f"{', '.join(from_sheets)} refer{'' if many else 's'} to detail {ref}, but {m['sheet']} "
                      f"has details {listed} and no detail {m['detail']}. Which detail is intended?"),
            evidence=evidence,
            facts={"sheet": m["sheet"], "detail": m["detail"], "details": m["details"][:12], "from": from_sheets},
        ))
    for w in wrong_details([(p, entry(p)) for p in pages], [(p, entry(p)) for p in every]):
        there = open_page(w["target"].document_id, w["target"].page_number)
        if there is not None and covers(w, there):
            continue
        ref = f"{w['detail']}/{w['sheet']}"
        from_sheets = sorted({page_label(p) for p, _ in w["places"]})
        likely = [(f"{k}/{sheet}", title) for (sheet, k), title in w["meant"][:3]]
        meant = " or ".join(f"{r} ({title})" for r, title in likely)
        spot = lambda p, box, quote, role: {
            "documentId": p.document_id, "pageNumber": p.page_number, "combinedPageNumber": p.combined_page_number,
            "sheetNumber": p.sheet_number, "chunkId": None, "quote": quote, "role": role,
            "bbox": box and {"x": box[0], "y": box[1], "width": round(box[2] - box[0], 2), "height": round(box[3] - box[1], 2)}}
        out.append(Finding(
            check_type="missing_detail",
            fingerprint=fingerprint("missing_detail", w["sheet"], w["detail"], w["about"]),
            confidence="medium",
            subject=f"\"{w['about']}\" points to {ref}, which is {w['title']}"[:120],
            question=(f"The note \"{w['about']}\" on {', '.join(from_sheets)} refers to detail {ref}, but {ref} is "
                      f"\"{w['title']}\". Is {meant} the detail intended? Please confirm and correct the reference."),
            # `_term`: the block may be a whole keynote list; the box is cut to the reference itself.
            evidence=[{**spot(p, box, f"{w['about']}: {ref}", "finding"), "_term": ref}
                      for p, box in w["places"][:MAX_EVIDENCE - 1]]
            + [spot(w["target"], None, f"{ref}: {w['title']}", "context")],
            facts={"sheet": w["sheet"], "detail": w["detail"], "note": w["about"], "title": w["title"],
                   "likely": [r for r, _ in likely], "from": from_sheets},
        ))
    return out, []
