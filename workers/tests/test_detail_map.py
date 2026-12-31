"""The project map and the missing-detail check (Leland "T.O.C. SEE 24/S4.02",
where S4.02 has details 6, 11, 21 and 26). Synthetic PDFs, no model, no database."""

import sys
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import fitz  # noqa: E402
import pytest  # noqa: E402

import detail_map as dm  # noqa: E402
from rfi_checks import Page  # noqa: E402


def _page(pid, sheet, n):
    return Page(id=pid, document_id="d", page_number=n, combined_page_number=n, sheet_number=sheet)


def _set(target_details=("6", "11", "21"), untitled_big=None, note="T.O.C. SEE 24/S4.02"):
    """Page 1: S4.10 with a note pointing at a detail. Page 2: S4.02 titling
    `target_details` (number, title, scale line under), plus optionally a
    number printed as large as a detail number but with no title."""
    doc = fitz.open()
    src = doc.new_page(width=1200, height=800)
    src.insert_text((400, 300), note, fontsize=8)
    tgt = doc.new_page(width=1200, height=800)
    for i, n in enumerate(target_details):
        x = 100 + 260 * i
        tgt.insert_text((x, 400), n, fontsize=14)
        tgt.insert_text((x + 30, 400), f"Wall Section Type {i + 1}", fontsize=10)
        tgt.insert_text((x + 32, 412), "3/4\" = 1'-0\"", fontsize=7)
    if untitled_big:
        tgt.insert_text((900, 600), untitled_big, fontsize=14)
    return doc


def _entries(doc):
    return [(_page("p1", "S4.10", 1), dm.read_page(doc[0])), (_page("p2", "S4.02", 2), dm.read_page(doc[1]))]


def test_read_page_reads_titles_symbols_and_sizes():
    doc = _set()
    src, tgt = dm.read_page(doc[0]), dm.read_page(doc[1])
    assert src["links"] and src["links"][0]["detail"] == "24" and src["links"][0]["sheet"] == "S4.02"
    assert set(tgt["details"]) == {"6", "11", "21"} and tgt["printed"]["21"] == 14.0


def test_a_symbol_to_a_detail_the_sheet_lacks_is_found():
    [m] = dm.missing_details(_entries(_set()), _entries(_set()))
    assert (m["sheet"], m["detail"], m["details"]) == ("S4.02", "24", ["6", "11", "21"])
    assert m["places"][0][0].sheet_number == "S4.10"


@pytest.mark.parametrize("why, doc", [
    ("the detail is there", _set(target_details=("6", "11", "24"))),
    ("the number is printed as big as a detail number: its title was missed", _set(untitled_big="24")),
    ("too few titles read to know the sheet's details", _set(target_details=("6", "11"))),
    ("the sheet is not in the set: dangling_reference's finding", _set(note="T.O.C. SEE 24/S9.99")),
    ("01 is detail 1: a callout may pad its number (Denver A-421)",
     _set(target_details=("1", "6", "11"), note="T.O.C. SEE 01/S4.02")),
])
def test_left_alone(why, doc):
    assert dm.missing_details(_entries(doc), _entries(doc)) == [], why


def test_a_titled_detail_exists_however_small_its_number_is_printed():
    doc = _set()
    doc[1].insert_text((900, 600), "24", fontsize=6)
    doc[1].insert_text((920, 600), "Wall Section Type 4", fontsize=10)
    doc[1].insert_text((922, 612), "3/4\" = 1'-0\"", fontsize=7)
    assert "24" in dm.read_page(doc[1])["details"]
    assert dm.missing_details(_entries(doc), _entries(doc)) == []


def test_a_number_printed_small_on_the_sheet_is_still_missing():
    """A "24" in a dimension or a note is not a detail."""
    doc = _set()
    doc[1].insert_text((900, 600), "24", fontsize=6)
    assert len(dm.missing_details(_entries(doc), _entries(doc))) == 1


class _FakeDb:
    """db.connect() stand-in: pages.detailMap as a dict, every UPDATE recorded."""

    def __init__(self, stored=None):
        self.stored, self.updates = dict(stored or {}), []

    @contextmanager
    def connect(self):
        yield self

    def execute(self, sql, params):
        if sql.startswith("UPDATE"):
            self.updates.append(params[2])
            self.stored[params[2]] = (params[0], params[1])
        self._rows = [(pid, *self.stored[pid]) for pid in params[0] if pid in self.stored] if sql.startswith("SELECT") else []
        return self

    def fetchall(self):
        return self._rows


def test_findings_read_each_page_once_and_word_the_question(monkeypatch):
    fake = _FakeDb()
    monkeypatch.setitem(sys.modules, "db", fake)
    doc = _set()
    pages = [_page("p1", "S4.10", 1), _page("p2", "S4.02", 2)]
    opened = []
    open_page = lambda d, n: opened.append(n) or doc[n - 1]

    [f], notes = dm.findings(pages, [], open_page)
    assert f.check_type == "missing_detail" and notes == []
    assert f.question == "S4.10 refers to detail 24/S4.02, but S4.02 has details 6, 11, 21 and no detail 24. Which detail is intended?"
    assert [e["role"] for e in f.evidence] == ["finding", "context"]
    assert f.evidence[0]["sheetNumber"] == "S4.10" and f.evidence[1]["sheetNumber"] == "S4.02"
    # the box is the note itself, in stored space
    x, y, w, h = (f.evidence[0]["bbox"][k] for k in ("x", "y", "width", "height"))
    assert "24/S4.02" in doc[0].get_textbox(fitz.Rect(x, y, x + w, y + h))
    assert sorted(fake.updates) == ["p1", "p2"] and sorted(opened) == [1, 2]

    # the second scan reads nothing: the map is saved on the page
    opened.clear()
    assert dm.findings(pages, [], open_page)[0][0].fingerprint == f.fingerprint
    assert opened == [] and len(fake.updates) == 2


def test_an_old_map_version_is_read_again(monkeypatch):
    fake = _FakeDb({"p1": ({"details": {}, "links": [], "printed": {}}, dm.MAP_VERSION - 1)})
    monkeypatch.setitem(sys.modules, "db", fake)
    doc = _set()
    dm.ensure([_page("p1", "S4.10", 1)], lambda d, n: doc[n - 1])
    assert fake.updates == ["p1"]


def test_a_review_finds_symbols_on_its_sheets_pointing_at_a_sheet_it_did_not_pick(monkeypatch):
    monkeypatch.setitem(sys.modules, "db", _FakeDb())
    doc = _set()
    src, tgt = _page("p1", "S4.10", 1), _page("p2", "S4.02", 2)
    open_page = lambda d, n: doc[n - 1]
    assert len(dm.findings([src], [], open_page, every=[src, tgt])[0]) == 1
    # reviewing only the target sheet: its own symbols point nowhere wrong
    assert dm.findings([tgt], [], open_page, every=[src, tgt])[0] == []


def test_a_review_reads_only_its_sheets_and_the_sheets_they_point_at(monkeypatch):
    """A review of 40 sheets in UT Law's 351 read all 351 on its first run (~22 minutes on one PC,
    with nothing logged) though a symbol can only be looked up on the sheet it names."""
    fake = _FakeDb()
    monkeypatch.setitem(sys.modules, "db", fake)
    doc = _set()
    src, tgt = _page("p1", "S4.10", 1), _page("p2", "S4.02", 2)
    others = [_page(f"x{i}", f"A9.{i:02d}", 2) for i in range(5)]  # sheets no symbol names
    opened = []
    open_page = lambda d, n: opened.append(n) or doc[n - 1]
    [f], _ = dm.findings([src], [], open_page, every=[src, tgt, *others])
    assert f.fingerprint == dm.findings([src], [], lambda d, n: doc[n - 1], every=[src, tgt])[0][0].fingerprint
    assert sorted(fake.updates) == ["p1", "p2"] and sorted(opened) == [1, 2]


def _entry(details=None, links=()):
    return {"details": details or {}, "links": [{"detail": d, "sheet": s, "bbox": [0, 0, 1, 1]} for d, s in links],
            "printed": {}}


S810 = _entry({"1": "SHEAR WALL STRAP CONN", "2": "HOLD DOWN ANCHOR", "3": "TOP PLATE SPLICE",
               "4": "SILL ANCHOR", "5": "TYP WALL BRACING"})


def test_details_on_a_sheet_the_set_points_into_but_never_at_are_hinted():
    plan = _entry(links=[("03", "S8.10"), ("4", "S8.10"), ("5", "s8.10"), ("9", "S8.11")])
    assert dm.unpointed("S8.10", S810, [S810, plan]) == [("1", "SHEAR WALL STRAP CONN"), ("2", "HOLD DOWN ANCHOR")]
    hint = dm.unpointed_hint("S8.10", S810, [S810, plan])
    assert '1/S8.10 "SHEAR WALL STRAP CONN"' in hint and "TYP" not in hint and "look for a reference" in hint


@pytest.mark.parametrize("why, sheet, entry, links", [
    ("the set barely points into this sheet", "S8.10", S810, [("3", "S8.10")]),
    ("too few titles read to trust", "S8.10", _entry({"1": "A", "2": "B"}), [("1", "S8.10")]),
    ("every detail pointed to", "S8.10", _entry({"1": "A", "2": "B", "3": "C"}), [("1", "S8.10"), ("2", "S8.10"), ("3", "S8.10")]),
    ("no sheet number", "", S810, [("3", "S8.10"), ("4", "S8.10"), ("1", "S8.10")]),
])
def test_unpointed_says_nothing(why, sheet, entry, links):
    assert dm.unpointed(sheet, entry, [entry, _entry(links=links)]) == []
    assert dm.unpointed_hint(sheet, entry, [entry, _entry(links=links)]) is None


def test_ensure_without_reading_returns_only_stored_entries(monkeypatch):
    fake = _FakeDb({"p1": (_entry(), dm.MAP_VERSION)})
    monkeypatch.setitem(sys.modules, "db", fake)
    opened = []
    out = dm.ensure([_page("p1", "S1", 1), _page("p2", "S2", 2)], lambda d, n: opened.append(n), read=False)
    assert len(out) == 1 and opened == [] and fake.updates == []


def _bubble(page, x, y, number, sheet, title):
    """A detail titled by its own bubble (9361): the number over the sheet's number, the
    title to its right, no scale line."""
    page.insert_text((x + 12, y), number, fontsize=9)
    page.insert_text((x, y + 11), sheet, fontsize=7)
    page.insert_text((x + 45, y + 3), title, fontsize=8)


def _wrong(note="4 THICKENED STAIR FOOTING PER 5/S3002-1, REFER TO ARCHITECTURAL DRAWINGS", there="BASEMENT WALL SECTION",
           elsewhere="STEEL STAIR FOOTING / FOUNDATION"):
    doc = fitz.open()
    for _ in range(3):
        doc.new_page(width=1200, height=800)
    doc[0].insert_text((300, 300), note, fontsize=8)
    _bubble(doc[1], 200, 500, "5", "S3002-1", there)
    _bubble(doc[2], 200, 500, "5", "S3003-1", elsewhere)
    pages = [_page("p1", "S1000-1", 1), _page("p2", "S3002-1", 2), _page("p3", "S3003-1", 3)]
    return doc, pages


def test_a_note_pointing_at_a_detail_of_something_else_is_found(monkeypatch):
    # 9361 S1000-1: 5/S3002-1 is a basement wall section; the stair footing is 5/S3003-1.
    monkeypatch.setitem(sys.modules, "db", _FakeDb())
    doc, pages = _wrong()
    [f], _ = dm.findings(pages, [], lambda d, n: doc[n - 1])
    assert f.check_type == "missing_detail"
    assert "5/S3002-1 is \"BASEMENT WALL SECTION\"" in f.question
    assert "5/S3003-1 (STEEL STAIR FOOTING / FOUNDATION)" in f.question
    assert [(e["sheetNumber"], e["role"]) for e in f.evidence] == [("S1000-1", "finding"), ("S3002-1", "context")]
    assert f.evidence[0]["_term"] == "5/S3002-1"


@pytest.mark.parametrize("why, kw", [
    ("the detail is about what the note says", {"there": "STAIR FOOTING AT WALL"}),
    ("no other detail is about it, so the words prove nothing (8027 5/S401)", {"elsewhere": "SLAB STEP AT DOOR"}),
    ("a title of one word says too little (8027 1/S502 FRAMING DETAIL)", {"there": "FRAMING DETAIL"}),
    ("a title printed without its spaces is still about it (9358 SHEARTAB)", {"there": "STAIRFOOTING BASE WALL"}),
    ("the note does not say what it is about", {"note": "4 SEE 5/S3002-1"}),
    ("the sentence before is another note", {"note": "STAIR FOOTING BELOW. DOWELS PER 5/S3002-1"}),
])
def test_a_note_is_left_alone(monkeypatch, why, kw):
    monkeypatch.setitem(sys.modules, "db", _FakeDb())
    doc, pages = _wrong(**kw)
    assert dm.findings(pages, [], lambda d, n: doc[n - 1])[0] == [], why


def test_a_detail_whose_own_notes_carry_the_words_is_the_right_one(monkeypatch):
    """Gatesville: "DOWEL FOOTING INTO EXISTING FOUNDATION" at FLATWORK AT EXTERIOR DOORS, which draws that dowel."""
    monkeypatch.setitem(sys.modules, "db", _FakeDb())
    doc, pages = _wrong()
    doc[1].insert_text((260, 420), "DOWEL STAIR INTO FOOTING", fontsize=8)
    assert dm.findings(pages, [], lambda d, n: doc[n - 1])[0] == []


# --- details numbered by sheet zone, and where they are called out (navy-tower bidder Q25) ---

STAIR = [["CONCRETE", "FILLED", "METAL", "PAN", "STAIR"]]


def _zoned():
    doc = fitz.open()
    page = doc.new_page(width=2448, height=1584)
    for x, y, number, title in ((783, 1500, "A2", "METAL PAN STAIR BASE"), (1475, 1500, "A4", "METAL PAN STAIR LANDING ANCHOR"),
                                (1287, 660, "C3", "METAL PAN STAIR TOP"), (115, 660, "C1", "DOOR HEAD - ELEVATOR")):
        page.insert_text((x, y), number, fontsize=18)
        page.insert_text((x + 47, y - 12), title, fontsize=18)
    page.insert_text((400, 400), "B3", fontsize=8)  # a room tag beside its name
    page.insert_text((415, 400), "LOCKER", fontsize=8)
    return page


def test_a_detail_numbered_by_sheet_zone_is_read_with_its_title():
    import review_aids

    got = dm.zone_titles(review_aids._display_lines(_zoned()))
    assert got == {"A2": "METAL PAN STAIR BASE", "A4": "METAL PAN STAIR LANDING ANCHOR", "C3": "METAL PAN STAIR TOP",
                   "C1": "DOOR HEAD - ELEVATOR"}
    # Two are not enough to say the sheet numbers its details this way.
    assert dm.zone_titles([l for l in review_aids._display_lines(_zoned()) if l[0] in ("A2", "METAL PAN STAIR BASE")]) == {}


def test_callouts_are_read_from_the_stored_text():
    texts = [("A-403", "C3\nSim\nA-541\nA2\nSim\nA-541"), ("A-404", "C1\nA-541"), ("A-603", "C1/A-541"), ("A-541", "A4\nA-541"),
             ("A-10", "A4\nA-5410"), ("A-11", "A4\nA-541.1")]
    assert dm.called_from(texts, "A-541") == {"C3": ["A-403"], "A2": ["A-403"], "C1": ["A-404", "A-603"]}
    assert dm.called_from([("S1.1", "03\nS8.10")], "S8.10") == {"3": ["S1.1"]}


def test_the_hint_names_the_picked_sheet_that_calls_out_none_of_the_elements_details():
    details = {"A2": "METAL PAN STAIR BASE", "C3": "METAL PAN STAIR TOP", "C1": "DOOR HEAD", "C2": "TYPICAL PAN STAIR RAIL"}
    texts = [("A-403", "C3\nSim\nA-541"), ("A-424", "A1\nA-543"), ("A-404", "C1\nA-541")]
    hint, silent = dm.use_hint("A-541", details, STAIR, texts, ["A-424", "A-541"])
    assert silent == ["A-424"]
    assert 'A2/A-541 "METAL PAN STAIR BASE": no callout found' in hint and '"METAL PAN STAIR TOP": called out on A-403' in hint
    assert "found on A-424." in hint and "DOOR HEAD" not in hint and "TYPICAL" not in hint
    # Quiet when the picked sheet does point to one, or when no sheet points to any (typical details).
    assert dm.use_hint("A-541", details, STAIR, texts, ["A-403"]) is None
    assert dm.use_hint("A-541", details, STAIR, texts[1:], ["A-424"]) is None
    assert dm.use_hint("A-541", {"C1": "DOOR HEAD"}, STAIR, texts, ["A-424"]) is None


def test_a_note_stored_bottom_up_is_read_top_down():
    """Madison 8595 S102S: read upwards, note 3's "PER 9/S301" followed note 4's ELEVATOR MASONRY WALLS."""
    said = ["3.", "PROVIDE ANGLE FRAMING", "PER 9/S301.", "4.", "ELEVATOR MASONRY WALLS:"]
    spots = [(0, 0), (20, 0), (20, 12), (0, 24), (20, 24)]
    lines = [{"dir": (1.0, 0.0), "bbox": (x, y, x + 50, y + 10), "text": t} for t, (x, y) in zip(said, spots)]
    assert [ln["text"] for ln in dm.reading_order(lines[::-1])] == said
    assert dm.reading_order(lines) == lines
    mixed = [lines[2], lines[0], lines[4]]  # not simply upside down
    assert dm.reading_order(mixed) == mixed


def test_a_voltage_over_a_sheet_number_is_no_detail():
    target = (_page("p1", "E-501", 1), _entry({"1": "A", "2": "B", "3": "C"}))
    target[1]["printed"] = {"1": 20, "2": 20, "3": 20}
    source = (_page("p2", "E-400", 2), _entry(links=[("208V", "E-501"), ("9", "E-501")]))
    assert [m["detail"] for m in dm.missing_details([source], [target])] == ["9"]


def test_a_lettered_view_of_a_titled_detail_is_not_missing():
    """VA San Diego: "21B/AE644" is the view "B. DOOR HEAD" of detail 21."""
    doc = _set(note="HEAD PER 21B/S4.02")
    assert dm.missing_details(_entries(doc), _entries(doc)) == []
    doc = _set(note="HEAD PER 24B/S4.02")
    assert [m["detail"] for m in dm.missing_details(_entries(doc), _entries(doc))] == ["24B"]


def test_a_number_kerned_into_two_pieces_is_one_number():
    """AE552's detail number "19" is stored as "1" and "9"."""
    line = lambda *spans: {"lines": [{"dir": (1, 0), "bbox": (100, 390, 114, 404), "spans": [
        {"text": t, "size": 14.0, "bbox": (100 + 7 * i, 390, 107 + 7 * i, 404)} for i, t in enumerate(spans)]}],
        "bbox": (100, 390, 114, 404)}

    class Page:
        rotation_matrix = fitz.Matrix(1, 1)

        def get_text(self, kind, **_):
            return {"blocks": [line("1", "9")]} if kind == "dict" else []

    assert dm.read_page(Page())["printed"]["19"] == 14.0


def test_a_title_bubble_naming_the_sheet_it_is_cut_on_is_no_pointer():
    """Lake Myra S1.3 titles its detail 4 "4" over "S1.2", the plan that calls it out as 4/S1.3."""
    big = {"1": 20, "2": 20, "3": 20}
    plan = (_page("p1", "S1.2", 1), _entry({"1": "A", "2": "B", "3": "C"}, links=[("4", "S1.3")]) | {"printed": big})
    details = (_page("p2", "S1.3", 2), _entry({"1": "A", "2": "B", "4": "POST BASE"}, links=[("4", "S1.2"), ("5", "S1.2")]) | {"printed": big})
    assert [m["detail"] for m in dm.missing_details([plan, details], [plan, details])] == ["5"]


def test_the_buildings_number_stamped_over_every_sheet_number_is_no_detail():
    """VA Lexington prints "204" over "S301" in each title block; one sheet missing its own detail is still found."""
    sheet = lambda n, link: (_page(f"p{n}", f"S30{n}", n),
                             _entry({"1": "A", "2": "B", "3": "C"}, links=[(link, f"S30{n}")]) | {"printed": {"1": 20, "2": 20, "3": 20}})
    stamped = [sheet(n, "204") for n in (1, 2, 3)]
    assert dm.missing_details(stamped, stamped) == []
    two = stamped[:2] + [sheet(3, "9")]
    assert [m["detail"] for m in dm.missing_details(two, two)] == ["204", "204", "9"]
