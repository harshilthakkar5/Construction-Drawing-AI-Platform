"""Check: a small concrete item the drawings call for and never size — no model.

Bollards, equipment pads, pole and sign bases, generator and dumpster pads are
drawn by one trade and poured by another, and the sheet that should size
them is the one nobody drew. Madison 9358: M301 and P501 say "REFER TO ARCHITECTURAL
PLANS FOR HOUSEKEEPING PAD DETAILS", the architect says "SEE MEP AND CIVIL", and no
sheet gives a thickness. 9782 Parks A101 places 4" and 8" concrete filled bollards at
fourteen doors with no footing anywhere in the set.

One finding per item per project, and only when NOTHING answers it. Answered means:
any structural sheet names it; a thickness, depth or height is printed with it; it is
the title of a detail, or a note sends it to one ("SEE 17/S501"); OCR text counts here.
Not a call for new work: existing or removed items, one left to another party, a
legend's symbol. A utility's transformer pad is built to the utility's own standard, so it is not read.
Silent when a structural or architectural sheet's text could not be read, or when the
note points at a discipline that is not in the project.
"""

from __future__ import annotations

import re
from collections import defaultdict

from rfi_checks import Chunk, Finding, Page, _cap, _evidence, _quote, _upper, fingerprint, page_label
from stairs import MIN_CHARS

CHECK = "concrete_item_no_detail"

# item → (how a drawing calls for it, how any answer names it, its library element, what to ask for)
ITEMS: dict[str, tuple[re.Pattern, re.Pattern, re.Pattern, str]] = {
    "equipment pads": (
        re.compile(r"\b(?:HOUSE[\s-]?KEEPING|(?:CONC(?:RETE|\.)?\s+)?EQUIP(?:MENT|\.)?)\s+PADS?\b"),
        re.compile(r"\b(?:HOUSE[\s-]?KEEPING|EQUIP(?:MENT|\.)?|CONC(?:RETE|\.)?)\s+PADS?\b(?!\s+FOOTINGS?)"),
        re.compile(r"housekeeping", re.I), "their thickness and sizes"),
    "bollards": (
        re.compile(r"\b(?:CONC(?:RETE|\.)?(?:[\s-]+FILLED)?\s+(?:STEEL\s+)?(?:PIPE\s+)?|PIPE\s+)BOLLARDS?\b"),
        re.compile(r"\bBOLLARDS?\b"),
        re.compile(r"bollard", re.I), "the bollard detail, with the footing diameter and depth"),
    "generator pad": (
        re.compile(r"\bGENERATOR\s+(?:CONC(?:RETE|\.)?\s+)?PADS?\b"),
        re.compile(r"\bGENERATOR\s+(?:AND\s+|CONC(?:RETE|\.)?\s+)?PADS?\b"),
        re.compile(r"generator pads", re.I), "its size and thickness"),
    "light pole bases": (
        re.compile(r"\bLIGHT\s+POLES?\b"),
        re.compile(r"\bPOLE\s+(?:CONC(?:RETE|\.)?\s+)?(?:BASES?|FOOTINGS?|FOUNDATIONS?)\b"),
        re.compile(r"light pole", re.I), "their diameter, depth and anchor bolts"),
    "flagpole base": (
        re.compile(r"\bFLAG\s?POLES?\b"),
        re.compile(r"\bFLAG\s?POLES?\b"),
        re.compile(r"flagpole", re.I), "its foundation diameter and depth"),
    "monument sign footing": (
        re.compile(r"\bMONUMENT\s+SIGNS?\b"),
        re.compile(r"\bMONUMENT\s+SIGNS?\b"),
        re.compile(r"monument|\bsign\b", re.I), "its footing size and depth"),
    "dumpster enclosure": (
        re.compile(r"\b(?:DUMPSTER|TRASH)\s+(?:PADS?|ENCLOSURES?)\b"),
        re.compile(r"\b(?:DUMPSTER|TRASH)\s+(?:PADS?|ENCLOSURES?)\b"),
        re.compile(r"dumpster", re.I), "the pad thickness and the enclosure footing"),
    # Madison 7528 A-521's stair stands on one, and no structural sheet thickens a slab.
    "thickened slab": (
        re.compile(r"\bTHICKENED\s+(?:CONC(?:RETE|\.)?\s+)?SLABS?\b(?=[^.]{0,25}\bSTRUCT)"),
        re.compile(r"\bTHICKEN\w*|\bTURN(?:ED)?[\s-]?DOWNS?\b"),
        re.compile(r"thicken", re.I), "its depth, width and extent"),
}
NAMED_IS_ANSWERED = {"light pole bases"}  # the plan calls for the pole; only its detail says "pole base"
# A site has one: existing on one sheet (Weldon Spring A-101 "EXISTING FLAGPOLE"), it is the bare name on another (C-102).
_THE_EXISTING = {"flagpole base": re.compile(r"\bEXIST(?:ING|\.)?\s+FLAG\s?POLES?\b"),
                 "monument sign footing": re.compile(r"\bEXIST(?:ING|\.)?\s+MONUMENT\s+SIGNS?\b")}
_SITE_PAD = re.compile(r"\b(?:DUMPSTER|TRASH|REFUSE)\b")
_LAYOUT = re.compile(r"\b(?:COORDINATE\s+WITH|LAYOUT\s+OF|MOUNTED|ON)\b[^.]*$|\b(?:TO|FROM)\s+(?:(?:THE|ANY|ALL)\s+)?$")
_NOT_NEW = re.compile(r"\b(?:EX(?:IST(?:ING|\.)?|ST)?|\(E\)|REMOVE\w*|DEMO\w*|RELOCATE\w*|EXPAND)\b|\bLEGEND\b")
_OTHERS = re.compile(r"\b(?:PER|BY)\s+(?:THE\s+)?(?:UTILITY|OTHERS|OWNER|VENDOR|MANUFACTURER)\b|\bUTILITY\s+COMPANY\b|\bAIMED\s+AT\b|\bSHOP\s+DRAWINGS?\b|\bWITH\s+APPROVED\b")
# A thickness, depth or height beside the item; the 6" a pad runs past its equipment is not one.
_SIZE = re.compile(r"""\d\s*["”]\s*(?:THICK|THK|DEEP|HIGH|H\b|TALL|DEPTH)|(?:DEPTH|THICKNESS|HEIGHT|EMBED\w*)\s*(?:OF\s*|=\s*|:\s*)?\d""")
_SIZE_BEFORE = re.compile(r"""(?<!['\d-])\d{1,2}(?:\s\d/\d)?\s*["”]\s*(?:THICK\s+|DEEP\s+|DEPTH\s+)?(?:CONC(?:RETE|\.)?\s+)?(?:HOUSE[\s-]?KEEPING\s+|EQUIP(?:MENT|\.)?\s+)?$""")
_TITLE = re.compile(r"""=\s*1'\s*-\s*0|\bN\.?T\.?S\b|\bNO(?:T\s+TO)?\s+SCALE\b|\bDETAILS?\b|\bSECTION\b""")
_TO_DETAIL = re.compile(r"\b(?:SEE|REFER\s+TO|PER|RE:?)\s+(?:DETAILS?\s+)?(?:(?:ON\s+)?(?:(?:SHEET|DRAWING)\s+)?)?(?:[A-Z]?\d{1,2}\s*/\s*)?[A-Z]{1,3}[\s.-]?\d{1,3}(?:\.\d+)?\b")
_TO_TRADE = re.compile(r"\b(?:SEE|REFER\s+TO|REFERENCE|RE:?)\s+(ARCH|CIVIL|STRUCT|ELEC|MECH)")
_OF = {"ARCH": "architectural", "CIVIL": "civil", "STRUCT": "structural", "ELEC": "electrical", "MECH": "mechanical"}


def is_about(item: str, element_name: str) -> bool:
    return item in ITEMS and bool(ITEMS[item][2].search(element_name))


# The sheet a pole base is drawn on. Listed in the index, its detail may be a picture nobody's text holds (Jennie Dean ES-303).
_POLE_SHEET = re.compile(r"\bSITE\s+LIGHTING\s+DETAILS?\b")


def answers(item: str, text: str) -> bool:
    """Whether this text sizes the item, titles a detail of it or sends it to one. Pure."""
    upper = _upper(text)
    if item == "light pole bases" and _POLE_SHEET.search(upper):
        return True
    for m in ITEMS[item][1].finditer(upper):
        before, after = upper[max(0, m.start() - 60):m.start()], upper[m.end():m.end() + 60]
        if item == "equipment pads" and _SITE_PAD.search(before):
            continue
        if item in NAMED_IS_ANSWERED and not _NOT_NEW.search(before):
            return True
        if _SIZE_BEFORE.search(before) or _SIZE.search(before[-25:] + m[0] + after) or _TO_DETAIL.search(after):
            return True
        # "SEE ARCH PLANS FOR HOUSEKEEPING PAD DETAILS" sends the reader on; it is no title.
        if _TITLE.search(before[-25:] + " | " + after[:35]) and not _TO_TRADE.search(before):
            return True
    return False


# A symbols or abbreviations list names the item beside the other site symbols, or under its initials (Cooper ISD C100;
# Solon C001's survey symbols, "SATELLITE DISH" over "FLAG POLE" over "SOIL BORINGS").
_SYMBOL = re.compile(r"\b(?:HYDRANT|PEDESTAL|MANHOLE|MAILBOX|METER|VALVE|UTILITY POLE|POWER POLE|CLEAN[\s-]?OUT|INLET|ANTENNA|YARD DRAIN|MARKER|HUB|PLUG|GUY|"
                     r"SATELLITE DISH|BENCH\s?MARK|CONTROL POINT|SOIL BORINGS?|MONITORING WELL|STUMP)\b")


def _in_a_list(upper: str, start: int, end: int) -> bool:
    """Whether the item stands alone on its line in a list of symbols or abbreviations. Pure."""
    above, _, head = upper[:start].rpartition("\n")
    tail, _, below = upper[end:].partition("\n")
    if head.strip(" |") or tail.strip(" |"):
        return False
    before, after = above.split("\n")[-4:], below.split("\n")[:4]
    initials = "".join(w[0] for w in upper[start:end].split())
    return before[-1].strip(" |") == initials or sum(bool(_SYMBOL.search(x)) for x in before + after) >= 2


def calls(item: str, text: str) -> list[tuple[int, int, str | None]]:
    """(start, end, discipline sent to) for every call for a new one of them. Pure."""
    upper = _upper(text)
    out = []
    for m in ITEMS[item][0].finditer(upper):
        before = upper[max(0, m.start() - 60):m.start()]
        near = before + m[0] + upper[m.end():m.end() + 90]
        if not (_NOT_NEW.search(near) or _OTHERS.search(near) or _LAYOUT.search(before[-30:]) or _in_a_list(upper, m.start(), m.end())):
            sent = _TO_TRADE.search(near)
            out.append((m.start(), m.end(), _OF[sent[1]] if sent else None))
    return out


def items_without_detail(pages: list[Page], chunks: list[Chunk]) -> tuple[list[Finding], list[str]]:
    by_page = {p.id: p for p in pages}
    text: dict[str, int] = defaultdict(int)
    for c in chunks:
        text[c.page_id] += len(c.text)
    of = lambda d: [p for p in pages if p.discipline == d]
    if not of("structural") or any(text[p.id] < MIN_CHARS for d in ("structural", "architectural") for p in of(d)):
        return [], []
    findings: list[Finding] = []
    notes: list[str] = []
    for item, (_, named, _, ask) in ITEMS.items():
        called = []
        for c in chunks:
            page = by_page.get(c.page_id)
            if page is None:
                continue
            if item in _THE_EXISTING and _THE_EXISTING[item].search(_upper(c.text)):
                break
            if answers(item, c.text) or (page.discipline == "structural" and named.search(_upper(c.text))):
                break
            if not c.ocr and page.sheet_number:
                called += [(page, c, *f) for f in calls(item, c.text)]
        else:
            if not called or any(d and not of(d) for *_, d in called):
                continue
            first: dict[str, tuple] = {}
            for call in sorted(called, key=lambda r: (r[4] is None, r[0].combined_page_number)):
                first.setdefault(call[0].id, call)
            rows = list(first.values())
            page, c, start, end, sent = rows[0]
            quote = _quote(c.text, start, end)
            sheets = ", ".join(page_label(r[0]) for r in rows[:4])
            findings.append(Finding(
                check_type=CHECK,
                fingerprint=fingerprint(CHECK, item),
                confidence="medium",
                subject=f"No detail or size given for the {item} ({sheets})",
                question=(f"{page_label(page)} calls for the {item} (\"{quote}\")"
                          + (f" and leaves the detail to the {sent} drawings" if sent else "")
                          + f", but no sheet in the set details it or gives its size. Please provide {ask}."),
                evidence=[_evidence(p, ch, _quote(ch.text, s, e), term=ch.text[s:e]) for p, ch, s, e, _ in rows[:5]],
                facts={"item": item, "sheets": [page_label(r[0]) for r in rows[:5]], "sentTo": sent or ""},
            ))
    return _cap(CHECK, findings, notes), notes
