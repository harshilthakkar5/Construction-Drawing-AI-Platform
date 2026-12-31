"""page_ocr: which pages are read, where each read line lands, and when a
picture is too coarse to read.

No OCR model runs here: a stand-in "engine" finds the solid black boxes drawn
on a synthetic page and reports each as one line. That is enough to test what
this module owns — tiling, the core rule, and mapping a box from a rendered
tile back to the page's UNROTATED space at 0/90/180/270 — and says nothing
about how well PaddleOCR reads.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import fitz  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

import ocr  # noqa: E402
import page_ocr  # noqa: E402


def _boxes_engine(pix, pad_to=None, stage="upload"):
    """Each connected run of black pixels -> one 'line' reading BOX."""
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, 0]
    dark = img < 60
    out = []
    seen = np.zeros_like(dark)
    ys, xs = np.nonzero(dark)
    for y, x in zip(ys, xs):
        if seen[y, x]:
            continue
        # flood the rectangle (they are axis-aligned and solid)
        x1 = x
        while x1 + 1 < dark.shape[1] and dark[y, x1 + 1]:
            x1 += 1
        y1 = y
        while y1 + 1 < dark.shape[0] and dark[y1 + 1, x]:
            y1 += 1
        seen[y : y1 + 1, x : x1 + 1] = True
        out.append(([[x, y], [x1 + 1, y], [x1 + 1, y1 + 1], [x, y1 + 1]], "BOX", 0.99))
    return out


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda stage="upload": True)
    monkeypatch.setattr(ocr, "image_lines", _boxes_engine)
    monkeypatch.setattr(ocr, "image_boxes", lambda pix, pad_to=None, stage="upload": [q for q, _, _ in _boxes_engine(pix)])


def _sheet(rotation=0, boxes=((100, 100, 160, 112),), size=(1200, 800)):
    doc = fitz.open()
    page = doc.new_page(width=size[0], height=size[1])
    for b in boxes:
        page.draw_rect(fitz.Rect(b), color=(0, 0, 0), fill=(0, 0, 0))
    page.set_rotation(rotation)
    return doc, page


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_a_read_line_lands_where_it_is_drawn_in_unrotated_space(engine, rotation):
    doc, page = _sheet(rotation, boxes=((100, 100, 160, 112), (900, 600, 1000, 640)))
    result = page_ocr.read(page)
    got = sorted(l.rect for l in result.lines)
    # Within a point and a half: the stand-in engine sees anti-aliased edges.
    assert len(got) == 2
    for rect, want in zip(got, [(100, 100, 160, 112), (900, 600, 1000, 640)]):
        assert rect == pytest.approx(want, abs=1.5)


def test_a_line_in_the_overlap_of_two_tiles_is_kept_once(engine):
    zoom = page_ocr.OCR_DPI / 72
    size = page_ocr.TILE_PX / zoom
    step = size * (1 - page_ocr.OVERLAP)
    # Straddles the first tile boundary, inside both tiles' clips.
    x = step + 5
    doc, page = _sheet(boxes=((x, 50, x + 40, 60),), size=(2 * size, 200))
    assert len(page_ocr.tiles(page.rect, zoom)) > 1
    assert len(page_ocr.read(page).lines) == 1


def test_tile_cores_cover_the_page_exactly_once():
    display = fitz.Rect(0, 0, 2592, 1728)
    pairs = page_ocr.tiles(display, page_ocr.OCR_DPI / 72)
    area = sum(core.width * core.height for _, core in pairs)
    assert area == pytest.approx(display.width * display.height)
    for clip, core in pairs:
        assert clip.contains(core)


def test_text_the_text_layer_already_has_is_not_read_again(engine):
    doc, page = _sheet(boxes=((100, 100, 160, 112), (300, 300, 340, 312)))
    page.insert_text((302, 310), "AB", fontsize=8)  # a text-layer word over the second box
    [line] = page_ocr.read(page).lines
    assert line.rect == pytest.approx((100, 100, 160, 112), abs=1.5)


def test_without_an_engine_nothing_is_claimed(monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda stage="upload": False)
    doc, page = _sheet()
    result = page_ocr.read(page)
    assert result.ran is False and result.lines == []


def _with_picture(px, rect, rotation=0):
    doc = fitz.open()
    page = doc.new_page(width=1200, height=800)
    pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, *px), False)
    pm.clear_with(255)
    page.insert_image(fitz.Rect(rect), pixmap=pm, rotate=rotation)
    return doc, page


def test_a_picture_reports_the_resolution_it_was_placed_at():
    doc, page = _with_picture((300, 200), (0, 0, 432, 288))  # 6 x 4 in
    [pic] = page_ocr.pictures(page)
    assert pic.dpi == pytest.approx(50, abs=0.5)
    assert pic.bits == 8


def test_a_picture_placed_rotated_is_measured_long_side_to_long_side():
    doc, page = _with_picture((300, 200), (0, 0, 288, 432), rotation=90)
    [pic] = page_ocr.pictures(page)
    assert pic.dpi == pytest.approx(50, abs=0.5)


def test_small_pictures_are_logos_not_schedules():
    doc, page = _with_picture((300, 200), (0, 0, 100, 80))
    assert page_ocr.pictures(page) == []


@pytest.mark.parametrize(
    "dpi,lines,readable,bits,illegible",
    [
        (67, 175, 42, 1, True),     # E0.05's panel schedules: 1-bit, strokes lost
        (96, 61, 36, 8, False),     # M0.02's certificate: coarse, but it reads
        (67, 3, 0, 1, False),       # a coarse photo, not a page of text
        (67, 100, 80, 1, False),    # coarse, and it still reads
        (72, 44, 0, 8, False),      # A0.01's product table: grey, readable by eye, OCR or not
        (72, 50, 17, 8, False),     # C-901's product sheet
    ],
)
def test_illegible_means_coarse_one_bit_full_of_text_and_mostly_unread(dpi, lines, readable, bits, illegible):
    assert page_ocr.Picture((0, 0, 1, 1), dpi, lines, readable, bits).illegible is illegible


def test_a_line_is_dropped_below_the_confidence_floor(monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda stage="upload": True)
    monkeypatch.setattr(ocr, "image_lines", lambda pix, pad_to=None, stage="upload": [(q, t, 0.5) for q, t, _ in _boxes_engine(pix)])
    doc, page = _sheet()
    assert page_ocr.read(page).lines == []


def test_the_detector_splitting_one_reading_keeps_the_longer():
    a = page_ocr.OcrLine("80", 0.99, (10, 10, 30, 20))
    b = page_ocr.OcrLine("8", 0.99, (11, 10, 19, 20))
    assert [l.text for l in page_ocr._dedupe([b, a])] == ["80"]


def test_plan_reads_shape_text_before_pictures(monkeypatch):
    # M0.02 has both: read for its pictures alone, its stroke-drawn
    # schedules were missed.
    monkeypatch.setattr(page_ocr.config, "OCR_SHAPE_TEXT_MIN_DRAWINGS", 5)
    doc, page = _with_picture((300, 200), (0, 0, 432, 288))
    page.insert_text((600, 600), "FEW WORDS", fontsize=8)
    for i in range(10):
        page.draw_line((600, 100 + i * 5), (700, 100 + i * 5))
    assert page_ocr.plan(page) == "text drawn as shapes"


def test_plan_leaves_an_ordinary_sheet_alone():
    doc = fitz.open()
    page = doc.new_page(width=1200, height=800)
    for i in range(500):
        page.insert_text((20 + (i % 20) * 55, 20 + (i // 20) * 25), f"W{i}", fontsize=6)
    assert page_ocr.plan(page) is None


def test_a_page_with_no_text_layer_is_always_read():
    doc, page = _sheet()
    assert page_ocr.plan(page) == "no text layer"


def test_ocr_chunks_carry_their_source(engine):
    doc, page = _sheet(boxes=((100, 100, 160, 112),))
    result = page_ocr.read(page)
    [c] = page_ocr.to_chunks(result, page)
    assert c.source_model == page_ocr.SOURCE_MODEL and c.kind == "text"
    assert c.source_settings["ocrVersion"] == page_ocr.OCR_VERSION
    assert c.bbox["x"] == pytest.approx(100, abs=1)


def test_touching_pictures_merge_into_one_region_and_separate_ones_do_not():
    R = fitz.Rect
    tiles = [R(0, 0, 216, 236), R(216, 0, 432, 236), R(0, 236, 216, 472), R(217, 237, 432, 472)]  # a 2x2 sheet, one seam 1pt off
    assert page_ocr.merge_touching(tiles) == [R(0, 0, 432, 472)]
    apart = [R(0, 0, 200, 200), R(300, 0, 500, 200)]
    assert page_ocr.merge_touching(apart) == apart
    # a chain merges through its middle, whatever the order
    chain = [R(0, 0, 100, 100), R(200, 0, 300, 100), R(100, 0, 200, 100)]
    assert page_ocr.merge_touching(chain) == [R(0, 0, 300, 100)]


def test_a_word_across_the_seam_of_two_tiled_pictures_is_read_whole(engine):
    doc = fitz.open()
    page = doc.new_page(width=1200, height=800)
    # one "word" printed IN the pictures, across their seam (380-420 x 190-202)
    left = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 300, 200), False)
    left.clear_with(255)
    left.set_rect(fitz.IRect(280, 90, 300, 102), (0, 0, 0))
    right = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 300, 200), False)
    right.clear_with(255)
    right.set_rect(fitz.IRect(0, 90, 20, 102), (0, 0, 0))
    page.insert_image(fitz.Rect(100, 100, 400, 300), pixmap=left)
    page.insert_image(fitz.Rect(400, 100, 700, 300), pixmap=right)
    page.insert_text((50, 780), "NOTE")  # a text layer, so the plan is the pictures
    result = page_ocr.read_page(page)
    assert result.reason == "pictures on the sheet"
    [line] = result.lines  # picture by picture this came back as two halves
    assert line.rect[0] == pytest.approx(380, abs=1) and line.rect[2] == pytest.approx(420, abs=1)


def _picture_page(printed: bool):
    """A sheet with a text layer and one picture; a black box is drawn over
    the picture as VECTOR linework, and printed inside its image if `printed`."""
    doc = fitz.open()
    page = doc.new_page(width=1200, height=800)
    pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 300, 200), False)
    pm.clear_with(255)
    if printed:
        pm.set_rect(fitz.IRect(50, 50, 110, 62), (0, 0, 0))
    page.insert_image(fitz.Rect(100, 100, 400, 300), pixmap=pm)
    page.draw_rect(fitz.Rect(250, 250, 300, 262), color=(0, 0, 0), fill=(0, 0, 0))
    page.insert_text((50, 780), "NOTE")
    return doc, page


def test_a_blank_picture_is_not_read_for_the_lines_drawn_over_it(engine):
    _, page = _picture_page(printed=False)
    result = page_ocr.read_page(page)
    assert result.reason == "pictures on the sheet" and result.lines == []
    _, page = _picture_page(printed=True)
    assert len(page_ocr.read_page(page).lines) == 2  # a printed picture is read, all of it


def test_a_picture_the_text_layer_covers_is_linework_and_not_read(engine):
    _, page = _picture_page(printed=True)
    for y in (130, 170, 210):  # the drawing's own words, exported as text, over the picture
        page.insert_text((120, y), "BEAM COLUMN")  # 6 words, 0.5 per sq in
    result = page_ocr.read_page(page)
    assert result.reason == "pictures on the sheet" and result.lines == []


def test_only_the_tiles_near_what_the_glance_finds_are_read_in_full(engine, monkeypatch):
    """A picture of linework with one printed label: every full-resolution tile
    is non-blank (the grey lines), but only those near the label are read."""
    doc = fitz.open()
    page = doc.new_page(width=1600, height=1200)
    pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 1500, 1100), False)
    pm.clear_with(255)
    pm.set_rect(fitz.IRect(1296, 950, 1326, 962), (0, 0, 0))  # the one label, between two lines,, printed in the picture
    page.insert_image(fitz.Rect(50, 50, 1550, 1150), pixmap=pm)
    for x in range(60, 1550, 40):  # linework: too pale for the stand-in engine, not blank
        page.draw_line((x, 50), (x, 1150), color=(0.6, 0.6, 0.6), width=1)
    page.insert_text((10, 1190), "NOTE")
    zoom_now, full_reads = {}, []
    real_tiles, real_lines = page_ocr.tiles, ocr.image_lines

    def tiles(region, zoom):
        for t in real_tiles(region, zoom):
            zoom_now["z"] = zoom
            yield t

    def lines(pix, pad_to=None, stage="upload"):
        if zoom_now["z"] == page_ocr.OCR_DPI / 72:
            full_reads.append(pix)
        return real_lines(pix, pad_to=pad_to, stage=stage)

    monkeypatch.setattr(page_ocr, "tiles", tiles)
    monkeypatch.setattr(ocr, "image_lines", lines)
    result = page_ocr.read_page(page)
    [line] = result.lines
    assert line.rect == pytest.approx((1346, 1000, 1376, 1012), abs=1.5)
    every = len(list(real_tiles(fitz.Rect(50, 50, 1550, 1150), page_ocr.OCR_DPI / 72)))
    assert 0 < len(full_reads) < every / 2


@pytest.fixture
def google(monkeypatch):
    """Pages read by Google Vision; the stand-in finds boxes like `engine`, and
    the local engine must never be asked for a page."""
    import config

    calls = []
    monkeypatch.setattr(config, "OCR_ENGINE_UPLOAD", "google")
    monkeypatch.setattr(config, "GOOGLE_VISION_API_KEY", "test-key")
    monkeypatch.setattr(ocr, "google_lines", lambda pix: calls.append(pix.irect) or _boxes_engine(pix))
    monkeypatch.setattr(ocr, "image_lines", lambda *a, **k: pytest.fail("a page went to the local engine"))
    monkeypatch.setattr(ocr, "image_boxes", lambda *a, **k: pytest.fail("a page was glanced at locally"))
    return calls


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_google_reads_a_page_in_one_call_and_lines_land_where_drawn(google, rotation):
    doc, page = _sheet(rotation, boxes=((100, 100, 160, 112), (900, 600, 1000, 640)), size=(3000, 2000))
    result = page_ocr.read(page)
    assert len(google) == 1  # one billed unit, however many tiles the local engine would cut
    assert result.engine == "google"
    got = sorted(l.rect for l in result.lines)
    assert len(got) == 2
    for rect, want in zip(got, [(100, 100, 160, 112), (900, 600, 1000, 640)]):
        assert rect == pytest.approx(want, abs=1.5)


def test_google_reads_a_sheet_of_pictures_whole_not_per_picture(google):
    _, page = _picture_page(printed=True)
    page.insert_image(fitz.Rect(600, 400, 900, 600), pixmap=fitz.Pixmap(page.get_pixmap(clip=fitz.Rect(100, 100, 400, 300)), 0))
    result = page_ocr.read_page(page)
    assert result.reason == "pictures on the sheet" and len(google) == 1
    assert page_ocr.to_chunks(result, page)[0].source_settings["engine"] == "google"


def test_google_without_a_key_falls_back_to_the_local_engine(monkeypatch, engine):
    import config

    monkeypatch.setattr(config, "OCR_ENGINE_UPLOAD", "google")
    monkeypatch.setattr(config, "GOOGLE_VISION_API_KEY", "")
    monkeypatch.setattr(ocr, "google_lines", lambda pix: pytest.fail("Google was called without a key"))
    doc, page = _sheet()
    result = page_ocr.read(page)
    assert len(result.lines) == 1 and result.engine != "google"


def test_google_is_not_called_for_a_sheet_whose_pictures_are_blank(google):
    _, page = _picture_page(printed=False)
    result = page_ocr.read_page(page)
    assert result.reason == "pictures on the sheet" and result.lines == [] and google == []


def test_image_infos_match_each_picture_to_its_own_xref_like_the_exact_way(monkeypatch):
    doc = fitz.open()
    page = doc.new_page(width=1200, height=800)
    for i, (shade, size) in enumerate([(0, (300, 200)), (255, (120, 90)), (128, (300, 200))]):
        pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, *size), False)
        pm.clear_with(shade)
        page.insert_image(fitz.Rect(10 + 380 * i, 10, 370 + 380 * i, 300), pixmap=pm)
    page = doc.reload_page(page)
    fast = page_ocr.image_infos(page)
    exact = doc.load_page(0).get_image_info(xrefs=True)
    assert [i["xref"] for i in fast] == [i["xref"] for i in exact] and len(set(i["xref"] for i in fast)) == 3
    # The private helper failing (or a future PyMuPDF dropping it) falls back to the exact way.
    monkeypatch.setattr(fitz, "JM_image_reporter", lambda pdf_page: [])
    assert [i["xref"] for i in page_ocr.image_infos(doc.load_page(0))] == [i["xref"] for i in exact]
    # One picture MuPDF cannot decode (Madison 8595) must not fail the page: the pictures come without xrefs.
    real = fitz.Page.get_image_info

    def undecodable(self, hashes=False, xrefs=False):
        if xrefs:
            raise RuntimeError("could not parse color space")
        return real(self)

    monkeypatch.setattr(fitz.Page, "get_image_info", undecodable)
    assert len(page_ocr.image_infos(doc.load_page(0))) == 3


def test_a_text_layer_with_no_letters_is_no_text_layer(monkeypatch):
    """Madison 8595's cover sheet: a coded font, so its sheet index read as nothing."""
    monkeypatch.setattr(page_ocr, "pictures", lambda page: [])

    class Sheet:
        def __init__(self, words):
            self.words = [(0, 0, 1, 1, t, 0, 0, i) for i, t in enumerate(words)]

        def get_text(self, _kind):
            return self.words

        def get_cdrawings(self):
            return []

    assert page_ocr.plan(Sheet(["%#$---05:9%.(+", "!&\'\'#$+%+$%&"] * 20)) == "no text layer"
    assert page_ocr.plan(Sheet(["20'-0\"", "FOOTING"] * 20)) is None


def test_a_symbol_letter_repeated_is_no_text(monkeypatch):
    # Rockford S401: 393 X's of slab mesh over notes drawn as strokes read as a sheet with text.
    monkeypatch.setattr(page_ocr.config, "OCR_SHAPE_TEXT_MIN_DRAWINGS", 0)
    monkeypatch.setattr(page_ocr.config, "OCR_SHAPE_TEXT_MAX_WORDS", 100)

    class Sheet:
        def __init__(self, words):
            self.words = [(0, 0, 0, 0, w) for w in words]

        def get_text(self, _kind):
            return self.words

        def get_cdrawings(self):
            return []

        def get_image_info(self):
            return []

    assert page_ocr.plan(Sheet(["FOOTING"] * 48 + ["X"] * 393)) == "text drawn as shapes"
    assert page_ocr.plan(Sheet(["FOOTING"] * 300 + ["X"] * 200)) is None
