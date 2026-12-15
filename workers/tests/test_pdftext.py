"""Symbol-font text read back as letters (pdftext.py)."""
import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pdftext  # noqa: E402


def _coded(s):
    return "".join(chr(0xF000 + ord(c)) for c in s)


def test_a_shifted_page_decodes_and_a_glyph_numbered_one_does_not():
    assert pdftext.shifted(_coded("A1.2A © 2024"))
    assert not pdftext.shifted("")  # Denver's glyph ids: codes under U+F020
    assert not pdftext.shifted("plain text")
    assert pdftext.decode([(1, 2, _coded("S8.13"))]) == [(1, 2, "S8.13")]
    assert pdftext.decode({"blocks": [{"text": _coded("SEE")}]}) == {"blocks": [{"text": "SEE"}]}


def test_install_decodes_every_output_shape_only_on_a_shifted_page(monkeypatch):
    pages = {"madison": _coded("SEE 1/S8.13"), "denver": "", "plain": "SEE 1/S8.13"}

    def fake(self, option="text", **kw):
        text = pages[self.name]
        return [(0, 0, 1, 1, text)] if option == "words" else text

    monkeypatch.setattr(fitz.Page, "get_text", fake)
    pdftext.install()
    pdftext.install()  # twice is harmless
    page = type("P", (), {})()
    for name, want in (("madison", "SEE 1/S8.13"), ("denver", ""), ("plain", "SEE 1/S8.13")):
        page.name = name
        assert fitz.Page.get_text(page) == want
        assert fitz.Page.get_text(page, "words")[0][4] == want
