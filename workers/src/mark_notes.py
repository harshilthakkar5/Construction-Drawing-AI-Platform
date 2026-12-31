"""Check: a plan's note at a mark giving another length than that mark's own schedule entry — no model.

Grand Island transfer station: S201 and S202 note at footing CF11-0C "EXTEND KEYWAY TO 7'-0\\"
BELOW TOP OF FTG.", and the footing schedule's CF11-0C row says "EXTEND KEYWAY 7'-6\\" BELOW TOP OF
FOOTING". One footing, one keyway, two depths.

Pure: pages and chunks in, findings out. Comparing ANY two notes that differ in one number was
noise (1,496 pairs over the local sets), so every link is needed:
  * the note names the mark and what it is ("AT 'CF11-0C' FOOTING"), the entry is the same mark
    without such a word after it (a schedule row), and each is read to the next mark of the family;
  * the length stands between the same words in both: the nearest word each side, and three of the
    nearest two each side ("EXTEND KEYWAY … BELOW TOP");
  * the notes agree with each other and the entries with each other, so one value faces one value;
  * structural and architectural sheets, never bar or spacing sizes, never OCR text.
Over thirty sets it fires once, on that keyway. shortcut: a note against a schedule's bare number
column (a THICKNESS cell) is not read; add it when a set shows one.
"""

from __future__ import annotations

import re

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _upper, fingerprint, normalize

CHECK = "mark_note_conflict"
# How far past a mark its note or schedule row is read.
REACH = 400
MIN_DIFF_IN = 1.0

_MARK = re.compile(r"""(?<![\w/.-])([A-Z]{1,4})-?\d{1,3}(?:[-.]\d{1,2})?[A-Z]?(?![\w/"-])""")
_ELEMENT = re.compile(r"""['"]?\s*(?:[A-Z]+\s+)?(FOOTING|FTG|PIER|WALL|COLUMN|BEAM|CAP|PAD|SLAB|LINTEL|PILASTER)S?\b""")
_LENGTH = re.compile(r"""(?<![#\d./])(?:(\d{1,3})'\s*-?\s*)?(\d{1,3})(?:\s+(\d{1,2})/(\d{1,2}))?\"(?!\s*(?:O\.?\s?C|O/C|X\b))""")
_BREAK = re.compile(r"[•;:#]|(?<!\.[A-Z])\.\s")
_WORD = re.compile(r"T\.O\.|\bT/|[A-Z]{3,}")
_FILLER = {"THE", "TYP", "TYPICAL", "AND", "WITH", "FOR", "CONT", "CONTINUOUS", "UNO"}
_SAME = {"T.O.": "TOP", "T/": "TOP", "FTG": "FOOTING", "CONC": "CONCRETE", "THK": "THICK", "FDN": "FOUNDATION"}


def lengths(text: str) -> list[tuple[float, tuple, re.Match, tuple[int, int]]]:
    """(inches, (the two words before nearest first, the two after), match, span of the phrase)
    for each length in an uppercase text that has a word on both sides. Pure."""
    found = list(_LENGTH.finditer(text))
    words = [w for w in _WORD.finditer(text) if w[0] not in _FILLER]
    breaks = [b.end() for b in _BREAK.finditer(text)]
    out = []
    for i, m in enumerate(found):
        lo = max([found[i - 1].end() if i else 0, *(b for b in breaks if b <= m.start())])
        hi = min([found[i + 1].start() if i + 1 < len(found) else len(text), *(b for b in breaks if b > m.end())])
        before = [w for w in words if lo <= w.start() and w.end() <= m.start()][-2:]
        after = [w for w in words if m.end() <= w.start() and w.end() <= hi][:2]
        if before and after:
            value = int(m[1] or 0) * 12 + int(m[2]) + (int(m[3]) / int(m[4]) if m[3] and int(m[4]) else 0)
            key = tuple(tuple(_SAME.get(w[0], w[0]) for w in side) for side in (before[::-1], after))
            out.append((value, key, m, (before[0].start(), after[-1].end())))
    return out


def same_place(a: tuple, b: tuple) -> bool:
    """Whether two lengths stand between the same words. Pure; (before, after) each."""
    return (a[0][0] == b[0][0] and a[1][0] == b[1][0]
            and sum(x == y for s, t in zip(a, b) for x, y in zip(s, t)) >= 3)


def mark_note_conflicts(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    # {mark: [(inches, words, page, evidence, printed length, quote)]}
    noted: dict[str, list] = {}
    entries: dict[str, list] = {}
    named: dict[str, tuple[str, str]] = {}
    for chunk in chunks:
        page = by_page.get(chunk.page_id)
        if (page is None or chunk.ocr or not page.sheet_number
                or page.discipline not in (None, "structural", "architectural")):
            continue
        upper = _upper(chunk.text)
        marks = list(_MARK.finditer(upper))
        for i, m in enumerate(marks):
            end = min(m.end() + REACH, next((n.start() for n in marks[i + 1:] if n[1] == m[1]), len(upper)))
            element = _ELEMENT.match(upper, m.end())
            key = normalize(m[0])
            if element:
                named.setdefault(key, (m[0], _SAME.get(element[1], element[1]).lower()))
            for value, words, at, span in lengths(upper[m.end():end]):
                said = chunk.text[m.end():end]
                quote = " ".join(said[slice(*span)].split())
                near = said[slice(*span)].split()[1 if len(words[0]) > 1 else 0]
                (noted if element else entries).setdefault(key, []).append(
                    (value, words, page, _evidence(page, chunk, quote, term=at[0], near=near), " ".join(at[0].split()), quote))

    findings: list[Finding] = []
    seen = set()
    for key, rows in noted.items():
        mark, element = named[key]
        for value, words, *_, printed, quote in rows:
            said = [r for r in rows if same_place(r[1], words)]
            listed = [r for r in entries.get(key, ()) if same_place(r[1], words)]
            place = (key, words[0][0], words[1][0])
            if (place in seen or not listed or any(r[0] != value for r in said)
                    or any(r[0] != listed[0][0] for r in listed) or abs(listed[0][0] - value) < MIN_DIFF_IN):
                continue
            seen.add(place)
            _, _, entry_page, entry, scheduled, entry_quote = listed[0]
            sheets = {r[2].sheet_number: r[3] for r in reversed(said)}
            findings.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, key, *words[0], *words[1]),
                confidence="medium",
                subject=f"{mark} {element}: {printed} in the plan note, {scheduled} in its schedule entry"[:120],
                question=(f"The note at {element} {mark} on {' and '.join(sorted(sheets))} says \"{quote}\", but the "
                          f"{mark} schedule entry on {entry_page.sheet_number} says \"{entry_quote}\". "
                          f"Which one governs, {printed} or {scheduled}?"),
                evidence=[*(sheets[s] for s in sorted(sheets)), entry],
                facts={"mark": mark, "element": element, "note": printed, "schedule": scheduled, "sheets": sorted(sheets)},
            ))
    notes: list[str] = []
    return _cap(CHECK, findings, notes), notes
