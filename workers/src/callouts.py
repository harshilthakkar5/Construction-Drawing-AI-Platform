"""Where a plan calls out a detail: section and detail symbols read off the
page's words, no model.

Two printed forms:
  * stacked — the detail number directly above the sheet it is drawn on,
    inside a circle ("3" over "S4.00"; Leland S8.13 cuts 3/S4.00 and 4/S4.00
    at BH/B7);
  * inline — the number and a slash, then the sheet, on one line beside a
    section triangle ("10/ S4.10" on Leland S2.31-A, RFI 009).

Positions are read in DISPLAY space, because "above" is how the sheet reads;
the box handed back is in the page's stored (unrotated) space like every other
stored box.
"""

from __future__ import annotations

import re

import fitz

import rfi_checks

_DETAIL_REF = re.compile(r"\b(\d+[A-Z]?)\s*/\s*([A-Z]{1,2}-?\d+(?:\.\d+)*[A-Z]?)\b", re.I)
_SYMBOL_NUMBER = re.compile(r"\d{1,3}[A-Z]?")
_INLINE_NUMBER = re.compile(r"^(\d{1,3}[A-Z]?)\s*/$")
_WORDS = re.compile(r"[A-Z]{4,}|", re.I)  # or the dash of "14 - MECH", stripped to nothing
_INLINE_WHOLE = re.compile(r"^(\d{1,3}[A-Z]?)/(.+)$")


def detail_ref(source: str | None) -> tuple[str, str] | None:
    """("3", "S4.00") from "detail 3/S4.00", or None. Pure."""
    m = _DETAIL_REF.search(source or "")
    return (m.group(1).upper(), m.group(2).upper()) if m else None


def display_words(page) -> list[tuple]:
    """A page's words with the box in DISPLAY space and the stored (unrotated) box kept."""
    m = page.rotation_matrix
    return [(*tuple(fitz.Rect(w[:4]) * m), w[4], tuple(w[:4])) for w in page.get_text("words")]


def _union(a: tuple, b: tuple) -> tuple:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _stored(w: tuple) -> tuple:
    return w[5] if len(w) > 5 else w[:4]


def section_callouts(words: list[tuple], sheet: str) -> list[dict]:
    """The section/detail symbols on a page that point at `sheet`. `words` are
    (x0, y0, x1, y1, text, unrotated_rect) with the box in DISPLAY space. Pure."""
    want = rfi_checks.normalize(sheet)
    if not want:
        return []
    # "107 SF" over an elevation marker is the room's area, not a detail number.
    units = [w for w in words if w[4].strip(".,").upper() in ("SF", "S.F", "SQFT", "SQ")]
    close = lambda w, u, gap: 0 <= u[0] - w[2] <= gap * (w[3] - w[1]) and abs(u[1] - w[1]) <= (w[3] - w[1]) / 2
    numbers = [w for w in words if _SYMBOL_NUMBER.fullmatch(w[4].strip()) and not any(close(w, u, 1) for u in units)]
    # "10 MECHANICAL" over MH000, MH101 … heads a part of the drawing list: the number runs straight on into words (Sioux
    # Falls GI102). A bubble's ring keeps a label beside its number further off.
    numbers = [w for w in numbers if not any(_WORDS.fullmatch(u[4].strip(" -.,")) and close(w, u, 0.6) for u in words)]
    slashed = [w for w in words if _INLINE_NUMBER.match(w[4].strip())]
    out = []
    for s in words:
        text = s[4].strip(".,;:")
        whole = _INLINE_WHOLE.match(text)
        if whole and rfi_checks.normalize(whole.group(2)) == want:
            out.append({"detail": whole.group(1).upper(), "sheet": sheet.upper(), "x": (s[0] + s[2]) / 2,
                        "y": (s[1] + s[3]) / 2, "rect": _stored(s), "form": "inline"})
            continue
        if rfi_checks.normalize(text) != want:
            continue
        cx, cy, height = (s[0] + s[2]) / 2, (s[1] + s[3]) / 2, s[3] - s[1]
        # "SEE 2 / A-101" written up a match line under grid bubble 23 is no symbol "23" (8238 A-101).
        # An elevation marker's sheet may be written upwards too ("7" over "I-403"), but with no slash before it.
        upright = height > 1.5 * (s[2] - s[0]) and any(
            abs((w[0] + w[2]) / 2 - cx) <= (s[2] - s[0]) / 2 and -1 <= w[1] - s[3] <= s[2] - s[0]
            for w in words if w[4].strip().endswith("/"))
        # "7 A-410" in one tag: the number beside the sheet is the detail, not a
        # room number printed above it (Denver A-410's "153").
        above = [(s[1] - n[3], n) for n in numbers
                 if not upright and abs((n[0] + n[2]) / 2 - cx) <= (s[2] - s[0]) / 2 and -0.5 * height <= s[1] - n[3] <= 2 * height]
        beside = [n for n in numbers if abs((n[1] + n[3]) / 2 - cy) <= height / 2 and 0 <= s[0] - n[2] <= height]
        if above and beside:
            n = min(beside, key=lambda w: s[0] - w[2])
            out.append({"detail": n[4].strip().upper(), "sheet": sheet.upper(), "x": (n[0] + s[2]) / 2, "y": cy,
                        "rect": _union(_stored(n), _stored(s)), "form": "inline"})
            continue
        if above:
            n = min(above, key=lambda t: t[0])[1]
            out.append({"detail": n[4].strip().upper(), "sheet": sheet.upper(), "x": cx, "y": (n[1] + s[3]) / 2,
                        "rect": _union(_stored(n), _stored(s)), "form": "stacked"})
            continue
        # "10/" then "S4.10" on one line: the number ends within a few points of the sheet.
        left = [n for n in slashed if abs((n[1] + n[3]) / 2 - cy) <= height / 2 and 0 <= s[0] - n[2] <= height]
        if left:
            n = min(left, key=lambda w: s[0] - w[2])
            out.append({"detail": _INLINE_NUMBER.match(n[4].strip()).group(1).upper(), "sheet": sheet.upper(),
                        "x": (n[0] + s[2]) / 2, "y": cy, "rect": _union(_stored(n), _stored(s)), "form": "inline"})
    return out


# Four digits may carry a package number ("S3002-1", 9361 garage); three or fewer with one is a mark ("C1-1").
_SHEET_WORD = re.compile(r"^[A-Z]{1,2}-?(?:\d{1,3}(?:\.\d{1,3}){0,2}(?:-[A-Z]{1,3})?|\d{4}(?:-[A-Z0-9]{1,3}){0,2})$")


def any_callouts(words: list[tuple]) -> list[dict]:
    """Every section/detail symbol on a page, whatever sheet it points at. Pure."""
    sheets = {w[4].strip(".,;:") for w in words if _SHEET_WORD.match(w[4].strip(".,;:"))}
    sheets |= {m.group(2) for w in words for m in [_INLINE_WHOLE.match(w[4].strip(".,;:"))]
               if m and _SHEET_WORD.match(m.group(2))}
    return [c for s in sorted(sheets) for c in section_callouts(words, s)]
