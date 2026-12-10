"""Text a PDF stores as "symbol font" codes, read back as the letters it shows.

Some CAD exports embed their fonts as symbolic TrueType fonts, and PyMuPDF then
reports every character as U+F000 plus its ASCII code: the sheet number "A1.2A"
comes back as "\\uf041\\uf031\\uf02e\\uf032\\uf041". On Madison's Bartillon Shelter
set (contract 9358) that was 246 of 247 sheets: no sheet number could be read,
no chunk carried a word, no check found anything.

`install()` wraps `fitz.Page.get_text` so every caller sees the letters. A page
is decoded only when it IS that shift: all of its private-use codes lie in
U+F020-U+F0FF (printable Latin-1: letters, digits, ©, °, ½) and none below U+F020. A font that numbers its
glyphs instead (Denver PD's architectural A-sheets: U+F001, U+F008 …) cannot be
decoded by any shift, and a page carrying such codes is returned untouched. A
page with no private-use codes costs one scan of the output and nothing else.

Not covered: `page.search_for` still matches the stored codes, so on such a
page a search for decoded words finds nothing (rfi_pinpoint then keeps its box).
"""

from __future__ import annotations

import fitz

_SHIFT = {0xF000 + c: c for c in range(0x20, 0x100)}
_LOW = range(0xF000, 0xF020)
_ALL = range(0xF000, 0xF100)


def shifted(text: str) -> bool:
    """True when `text`'s private-use codes are all Latin-1 shifted to U+F0xx. Pure."""
    seen = False
    for ch in text:
        o = ord(ch)
        if o in _ALL:
            if o in _LOW or o not in _SHIFT:
                return False
            seen = True
    return seen


def decode(value):
    """`value` (a get_text result: str, list, tuple or dict) with shifted codes
    turned back into Latin-1. Pure."""
    if isinstance(value, str):
        return value.translate(_SHIFT)
    if isinstance(value, list):
        return [decode(v) for v in value]
    if isinstance(value, tuple):
        return tuple(decode(v) for v in value)
    if isinstance(value, dict):
        return {k: decode(v) for k, v in value.items()}
    return value


def _has_codes(value) -> bool:
    if isinstance(value, str):
        return any(ord(ch) in _ALL for ch in value)
    if isinstance(value, (list, tuple)):
        return any(_has_codes(v) for v in value)
    if isinstance(value, dict):
        return any(_has_codes(v) for v in value.values())
    return False


def install() -> None:
    """Wrap fitz.Page.get_text once per process. Safe to call more than once."""
    original = fitz.Page.get_text
    if getattr(original, "_pdftext", False):
        return

    def get_text(self, *args, **kwargs):
        out = original(self, *args, **kwargs)
        if not _has_codes(out):
            return out
        plain = out if isinstance(out, str) and not args and not kwargs else original(self)
        return decode(out) if shifted(plain) else out

    get_text._pdftext = True
    fitz.Page.get_text = get_text
