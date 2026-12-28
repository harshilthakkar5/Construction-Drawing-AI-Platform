"""A "By element" review: library questions asked in the client's words, and
the code checks those questions (and the catalogue questions) link to."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402
import rfi_review as rr  # noqa: E402

SCOPE = {
    "library": {
        "element": {"id": "CE-03-01", "name": "Drilled piers", "variants": "Straight shaft, belled",
                    "attributes": "Diameter, bell size, tip elevation", "triggers": "Pier mark not in schedule"},
        "questions": [
            {"id": "CE-03-01-Q01", "text": "Does every pier mark on the plan appear in the pier schedule?",
             "category": "Documentation / Missing Info", "source": "library", "codeChecks": ["unscheduled_mark", "unmarked_element"]},
            {"id": "c-1", "text": "Does every pier mark … ? → Which mark is the pier at A1/BK?", "category": None,
             "source": "custom", "codeChecks": []},
        ],
    }
}


def test_library_questions_become_review_questions_in_their_own_words():
    lib = rr.library_checks(SCOPE)
    assert list(lib) == ["CE-03-01-Q01", "c-1"]
    q = lib["CE-03-01-Q01"]
    assert q["originalQuestion"] == "Does every pier mark on the plan appear in the pier schedule?"
    assert q["requiredObservations"] == ["Diameter", "bell size", "tip elevation"]
    assert "Pier mark not in schedule" in q["candidateRules"]
    assert lib["c-1"]["source"] == "custom"
    assert rr.library_checks({}) == {}


def test_prompts_carry_catalogue_and_library_questions():
    lib = rr.library_checks(SCOPE)
    catalogue = {**rr.CHECKS, **lib}
    questions = rr.discovery_questions(["F04", "CE-03-01-Q01", "c-1"], catalogue)
    assert "F04" in questions and "Which mark is the pier at A1/BK?" in questions
    assert "Pier mark not in schedule" in rr.reasoning_system(["CE-03-01-Q01"], catalogue)
    # The default catalogue is untouched for every other caller.
    assert "CE-03-01-Q01" not in rr.discovery_questions(["F04"])


def test_code_checks_credit_every_question_they_answer():
    lib = rr.library_checks(SCOPE)
    linked = rr.code_checks_for(["F04", "G01", "CE-03-01-Q01", "c-1"], lib)
    assert linked["unmarked_element"] == ["F04", "CE-03-01-Q01"]
    assert linked["unscheduled_mark"] == ["CE-03-01-Q01"]
    assert "grid_mismatch" in linked and linked["grid_mismatch"] == ["G01"]
    assert rr.code_checks_for(["c-1"], lib) == {}


def test_outcomes_cover_library_questions():
    lib = rr.library_checks(SCOPE)
    asked = ["F04", *lib]
    results = rr.check_results(list(rr.CHECKS) + list(lib), asked, {}, [], [], [], {"CE-03-01-Q01": 1})
    assert results["CE-03-01-Q01"]["outcome"] == "candidate_found"
    assert results["c-1"]["outcome"] == "insufficient_evidence"
    assert results["G02"]["outcome"] == "not_selected"


def test_a_mark_finding_answers_only_its_own_elements_library_questions():
    pile = rr.rfi_checks.Finding("unmarked_element", "fp", "high", "Element with no type mark", "?", [],
                                 facts={"examples": ["P30-12", "P24-10"]})
    angle = rr.rfi_checks.Finding("unscheduled_mark", "fp2", "medium", "A8 not scheduled", "?", [], facts={"mark": "A8"})
    ref = rr.rfi_checks.Finding("dangling_reference", "fp3", "high", "S-501 missing", "?", [])
    linked = {"unmarked_element": ["F04", "CE-12-01-U-01"], "unscheduled_mark": ["CE-12-01-U-01"],
              "dangling_reference": ["CE-12-01-U-07"]}
    bolts = {"name": "Anchor bolts", "variants": "Column anchor bolts"}
    piers = {"name": "Drilled piers / caissons", "variants": "Straight shaft"}
    assert rr.credited(pile, linked, bolts) == ["F04"]  # the catalogue question keeps its link
    assert rr.credited(pile, linked, piers) == ["F04", "CE-12-01-U-01"]
    assert rr.credited(angle, linked, piers) == []  # unknown prefix: no library question
    assert rr.credited(ref, linked, bolts) == ["CE-12-01-U-07"]  # not a mark check
    assert rr.credited(pile, linked, {"name": "Pile caps", "variants": "Single, 2-pile caps"}) == ["F04"]


def test_the_ai_is_told_what_the_code_checked_found_or_not():
    pile = rr.rfi_checks.Finding("unmarked_element", "fp", "high", "Element with no type mark", "?", [])
    block = rr.checked_by_code_block(["unmarked_element", "unscheduled_mark", "grid_mismatch"], [pile], ["S2.20", "S2.30-B"])
    assert "(S2.20, S2.30-B)" in block
    assert "an element drawn with no type mark: 1 found" in block
    assert "a mark with no row in its schedule: nothing found" in block
    assert "grid_mismatch" not in block and "not proof" in block
    assert rr.checked_by_code_block([], [], ["S2.20"]) == ""


def test_parse_length_reads_one_printed_length_and_nothing_else():
    assert rr.parse_length('8"') == 8
    assert rr.parse_length("1'-4\"") == 16
    assert rr.parse_length("1' - 4 1/2\" thick") == 16.5
    assert rr.parse_length("-23'-0\"") == -276
    assert rr.parse_length('8" (concrete)') == 8
    for not_one in ['#5 @ 10" EA WAY', "verify with mfr", '8" or 10"', "", None, "18 x 24"]:
        assert rr.parse_length(not_one) is None, not_one


def _row(source, value, ev, *, entity="Elevator pit slab", location="BH/B7", field="thickness", check="CE-05-01-U-03"):
    return {"checkId": check, "entity": entity, "location": location, "source": source,
            "fields": [{"name": field, "value": value, "state": "supported", "evidenceIds": ev, "derived": False}]}


def test_two_sources_printing_different_lengths_make_one_conflict_leland_rfi_007():
    inv = [_row("detail 3/S4.00", '8"', ["ev3"]), _row("detail 4/S4.00", "1'-4\"", ["ev4"]),
           _row("detail 5/S4.00", "1'-4\"", ["ev5"])]
    [c] = rr.value_conflicts(inv)
    assert c["kind"] == "conflict" and c["fromValues"] and set(c["evidenceIds"]) == {"ev3", "ev4"}
    assert "detail 3/S4.00 gives 8\"" in c["issue"] and "detail 4/S4.00 gives 1'-4\"" in c["issue"]


def test_no_conflict_when_values_agree_sources_overlap_or_elements_differ():
    assert rr.value_conflicts([_row("detail 4", "1'-4\"", ["ev4"]), _row("detail 5", '16"', ["ev5"])]) == []
    assert rr.value_conflicts([_row("detail 3", '8"', ["ev3"]), _row("detail 4", "1'-4\"", ["ev3"])]) == []
    assert rr.value_conflicts([_row("detail 3", '8"', ["ev3"], location="A1"), _row("detail 4", "1'-4\"", ["ev4"], location="B7")]) == []
    assert rr.value_conflicts([_row("detail 3", '8"', ["ev3"], field="slab"), _row("detail 4", "1'-4\"", ["ev4"], field="wall")]) == []
    # a value that is not one length is never compared
    assert rr.value_conflicts([_row("d3", '#5 @ 10"', ["ev3"]), _row("d4", '#6 @ 12"', ["ev4"])]) == []


def test_a_location_that_only_names_the_detail_is_not_a_place():
    # The real Sonnet run wrote each row's location as its own detail: still one pit.
    inv = [_row("detail 3/S4.00", '8"', ["ev3"], location="S4.00 detail 3"),
           _row("detail 4/S4.00", "1'-4\"", ["ev4"], location="S4.00 detail 4")]
    assert len(rr.value_conflicts(inv)) == 1
    assert rr._place("detail 3 at BH/B7") == rr._place("B7-BH") == "b7 bh"
    assert rr._place("3/S4.00") == rr._place("Sheet A0.31") == ""
    # real places still keep two rows apart
    assert rr.value_conflicts([_row("d3", '8"', ["ev3"], location="S4.00 detail 3 at A1"),
                               _row("d4", "1'-4\"", ["ev4"], location="S4.00 detail 4 at B7")]) == []


def test_the_guard_lets_the_codes_two_detail_conflict_stand_on_one_sheet_only():
    ev = {e: rr.Evidence(id=e, kind="crop", document_id="d", page_number=73, combined_page_number=73,
                         sheet_number="S4.00", side=None, bbox={"x": 1, "y": 1, "width": 9, "height": 9})
          for e in ("ev3", "ev4")}
    [c] = rr.value_conflicts([_row("detail 3/S4.00", '8"', ["ev3"]), _row("detail 4/S4.00", "1'-4\"", ["ev4"])])
    decision = {"subject": "Elevator pit slab thickness 8\" vs 1'-4\"", "question": "Which governs at BH/B7: 8\" or 1'-4\"?"}
    assert rr.guard(c, decision, ev, []) is None  # the printed values ground the numbers
    model_made = dict(c, fromValues=False)
    assert rr.guard(model_made, decision, ev, []) == "a conflict needs two sources, and it cites one page"


def _detail_sheet(rotation=0):
    """A detail sheet as a person SEES it: titles under their details in display
    space. A rotated CAD sheet stores its content sideways so it displays
    upright, so text is placed through the derotation and turned with the page."""
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=1600, height=1200) if rotation in (0, 180) else doc.new_page(width=1200, height=1600)
    page.set_rotation(rotation)

    def put(x, y, text, size):
        page.insert_text(fitz.Point(x, y) * page.derotation_matrix, text, fontsize=size, rotate=rotation)

    for x, title, inside in ((100, "ELEVATOR PIT DETAIL", "SLABA8IN"), (600, "SUMP PIT DETAIL", "SUMPX"), (1100, "ELEVATOR PIT DETAIL", "SLABB16IN")):
        put(x + 40, 300, inside, 12)       # drawn above its title
        put(x, 560, title, 14)
        put(x, 580, 'SCALE: 3/4" = 1\'-0"', 9)
    put(100, 900, "SEE ELEVATOR PIT", 10)
    put(100, 920, 'SCALE: 1/8" = 1\'-0"', 9)  # a note over a scale is still not a title
    return doc, page


def test_close_ups_aim_at_the_details_whose_titles_name_the_element():
    assert rr.element_title_words("Elevator pits") == [["ELEVATOR", "PIT"]]
    assert rr.element_title_words("Drilled piers / caissons (CIDH)") == [
        ["DRILLED", "PIER"], ["CAISSON"], ["DRILLED", "FOOTING"], ["DRILLED", "SHAFT"]]
    # Drafters' names for an element count too (Leland: PIER CAP, BASEMENT WALL).
    assert ["PIER", "CAP"] in rr.element_title_words("Pile caps")
    assert ["BASEMENT", "WALL"] in rr.element_title_words("Retaining walls (building)")
    for rotation in (0, 90):
        doc, page = _detail_sheet(rotation)
        regions = rr.detail_regions(page, [["ELEVATOR", "PIT"]], 3)
        inside = [" ".join(w[4] for w in page.get_text("words", clip=r)) for r in regions]
        assert len(regions) == 2, (rotation, inside)
        assert any("SLABA8IN" in t for t in inside) and any("SLABB16IN" in t for t in inside), (rotation, inside)
        assert not any("SUMPX" in t for t in inside), (rotation, inside)
        assert rr.detail_regions(page, [["ELEVATOR", "PIT"]], 1) == regions[:1]
        assert rr.detail_regions(page, [], 3) == [] and rr.detail_regions(page, [["PILE", "CAP"]], 3) == []


def test_details_a_reviewed_plan_cuts_get_the_close_ups_first():
    """Leland S4.10: details 13 and 8 are titled BASEMENT WALL DETAIL, detail 10 only "10/S4.10" — and
    S2.31-A cuts 10 (RFI 009). Both slots went to 13 and 8; the project map says which details to show."""
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=2000, height=1200)
    for x, y, num, title, inside in ((100, 500, "15", "TOPPING SLAB TRANSITION DETAIL", "TOPX"),
                                     (1100, 500, "10", "10/S4.10", "TENX"),
                                     (100, 1000, "13", "BASEMENT WALL DETAIL", "THIRTEENX"),
                                     (1100, 1000, "8", "BASEMENT WALL DETAIL", "EIGHTX")):
        page.insert_text((x + 60, y - 200), inside, fontsize=12)
        page.insert_text((x - 40, y), num, fontsize=14)
        page.insert_text((x, y), title, fontsize=12)
        page.insert_text((x, y + 18), 'SCALE: 3/4" = 1\'-0"', fontsize=9)
    walls = rr.element_title_words("Retaining walls (building)")

    def shown(cut=frozenset(), alternatives=walls):
        markers = ("TOPX", "TENX", "THIRTEENX", "EIGHTX")
        return [[m for m in markers if m in {w[4] for w in page.get_text("words", clip=r)}]
                for r in rr.detail_regions(page, alternatives, 2, cut)]

    assert shown() == [["THIRTEENX"], ["EIGHTX"]]                 # by title alone, top to bottom
    assert shown({"10", "13"}) == [["TENX"], ["THIRTEENX"]]       # what the plan cuts comes first
    assert shown({"8"}) == [["EIGHTX"], ["THIRTEENX"]]            # cut beats higher on the sheet
    assert shown({"15"}) == [["THIRTEENX"], ["EIGHTX"]]           # cut, but titled as something else
    assert shown({"10"}, alternatives=[]) == [["TENX"]]           # a bare reference counts only when cut


def test_the_project_map_says_which_details_the_reviewed_sheets_cut(monkeypatch):
    import sys
    import detail_map

    entries = {("d", 1): {"links": [{"detail": "10", "sheet": "S4.10"}, {"detail": "8", "sheet": "s4.10"}]},
               ("d", 2): {"links": [{"detail": "24", "sheet": "S4.02"}]}}
    monkeypatch.setattr(detail_map, "ensure", lambda pages, open_page: entries)
    scope = {"pages": [{"pageId": "p1", "documentId": "d", "pageNumber": 1}, {"pageId": "p2", "documentId": "d", "pageNumber": 2}]}
    assert rr.details_cut(scope, None) == {"S4.10": {"10", "8"}, "S4.02": {"24"}}

    def broken(pages, open_page):
        raise RuntimeError("database down")
    monkeypatch.setattr(detail_map, "ensure", broken)
    assert rr.details_cut(scope, None) == {}  # never fails a review: only the title order is lost


def test_a_title_touching_its_scale_line_is_still_a_title_and_its_cell_reaches_the_next_column():
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=1600, height=1200)
    page.insert_text((150, 300), "CAPA", fontsize=12)
    page.insert_text((700, 300), "CAPB", fontsize=12)              # still this detail's cell
    page.insert_text((100, 580), "24/S0.03 COLUMN PIER CAP PLANS", fontsize=19)
    page.insert_text((190, 584), 'SCALE: 3/4" = 1\'-0"', fontsize=9)  # overlaps the title, starts right of it
    page.insert_text((1000, 580), "OTHER DETAIL", fontsize=19)
    page.insert_text((1000, 600), 'SCALE: 3/4" = 1\'-0"', fontsize=9)
    [region] = rr.detail_regions(page, rr.element_title_words("Pile caps"), 3)
    words = " ".join(w[4] for w in page.get_text("words", clip=region))
    assert "CAPA" in words and "CAPB" in words and "OTHER" not in words


def test_a_set_aside_proposal_keeps_what_keep_as_rfi_needs_and_only_grounded_wording():
    ev = {
        "E1": rr.Evidence(id="E1", kind="text", document_id="d", page_number=4, combined_page_number=4,
                          sheet_number="S4.00", side=None, bbox={"x": 1, "y": 2, "width": 3, "height": 4},
                          text="PIER P-3 BOTTOM ELEVATION SEE CIVIL"),
        "E2": rr.Evidence(id="E2", kind="description", document_id="d", page_number=4, combined_page_number=4,
                          sheet_number="S4.00", side=None, bbox=None, text="a pier"),
    }
    candidate = {"checkId": "F04", "kind": "missing", "element": "P-3", "location": "S4.00",
                 "issue": "Bottom elevation of P-3 is not given.", "evidenceIds": ["E1", "E2"]}
    ok = {"subject": "P-3 bottom elevation", "question": "What is the bottom elevation of P-3?"}
    entry = rr.set_aside_entry(candidate, "the detail refers to civil", "model", ok, ev, [])
    assert entry["subject"] == ok["subject"] and entry["questionSource"] == "model"
    assert [e["evidenceId"] for e in entry["evidence"]] == ["E1"]  # a description pins nothing
    assert entry["fingerprint"] == rr.fingerprint(candidate, ev, [])
    # Wording that names something the evidence lacks falls back to the template.
    invented = {"subject": "P-3 at 12 ft", "question": "Is P-3 at 12 ft below grade?"}
    entry = rr.set_aside_entry(candidate, "rejected", "model", invented, ev, [])
    assert entry["questionSource"] == "template" and "12" not in entry["question"]
    # A guard rejection never reuses the model's wording, however grounded.
    assert rr.set_aside_entry(candidate, "x", "guard", ok, ev, [])["questionSource"] == "template"


def _tagged_plan(rotation: int):
    """A pier plan as a person SEES it: 40 typical tags with their elevation
    printed under each, and a core of four unusual ones near the top left."""
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=3456, height=2592) if rotation in (0, 180) else doc.new_page(width=2592, height=3456)
    page.set_rotation(rotation)

    def put(x, y, text):
        page.insert_text(fitz.Point(x, y) * page.derotation_matrix, text, fontsize=8, rotate=rotation)

    for i in range(40):
        x, y = 1500 + (i % 8) * 200, 1200 + (i // 8) * 250
        put(x, y, "P30-18")
        put(x, y + 10, "(-26'-2\")")
    for x, y, tag, value in ((700, 700, "P42-10", "(-29'-10\")"), (780, 760, "P24-10", "(-29'-10\")"),
                             (860, 700, "GB4", "(-29'-10\")"), (760, 820, "P36-30", "(-26'-2\")")):
        put(x, y, tag)
        put(x, y + 10, value)
    return doc, page


def test_a_plans_close_up_goes_where_it_departs_from_its_own_pattern():
    """Leland RFIs 002 and 004 are in S2.30-B's shear-wall core, where its piers
    stop being typical; the review's one close-up was the whole sheet again."""
    import fitz
    for rotation in (0, 90):
        doc, page = _tagged_plan(rotation)
        [region] = rr.plan_regions(page, 1)
        shown = fitz.Rect(region * page.rotation_matrix).normalize()
        for word in page.get_text("words"):
            if word[4] in ("P42-10", "P24-10", "GB4", "P36-30"):
                centre = (fitz.Rect(word[:4]).tl + fitz.Rect(word[:4]).br) / 2
                assert region.contains(centre), (rotation, word[4])  # unrotated space, as stored
        assert shown.width < page.rect.width / 2 and shown.height < page.rect.height / 2  # a close-up, not the sheet
        assert rr.plan_regions(page, 0) == []


def test_a_sheet_without_enough_tags_or_without_rare_ones_gets_no_plan_close_up():
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=3456, height=2592)
    for i in range(40):
        page.insert_text((1500 + (i % 8) * 200, 1200 + (i // 8) * 250), "P30-18", fontsize=8)
        page.insert_text((1500 + (i % 8) * 200, 1210 + (i // 8) * 250), "(-26'-2\")", fontsize=8)
    assert rr.plan_regions(page, 2) == []  # every tag typical
    assert rr.plan_regions(fitz.open().new_page(width=3456, height=2592), 2) == []


# --- Accuracy pass (cleaned up from an outside patch) -------------------------


def test_parse_length_reads_datums_unicode_quotes_and_hyphen_fractions():
    assert rr.parse_length('EL. 104\'-6"') == 1254
    assert rr.parse_length('T.O.S. -23\'-0"') == -276
    assert rr.parse_length("1′-4-1/2″") == 16.5
    assert rr.parse_length('+12\'-4"') == 148
    assert rr.parse_length('8" min') == 8 and rr.parse_length('24" dia.') == 24
    assert rr.parse_length('1/0"') is None  # a zero denominator is not a length


def test_value_conflicts_matches_field_names_and_grid_pairs_written_differently():
    """Leland RFI 007's shape: one detail says "pit slab thickness" at "Grid
    BH/B7", another "thickness" at "B7-BH". Same element, same field."""
    inv = [
        _row("detail 3/S4.00", '8"', ["ev3"], field="pit slab thickness", location="Grid BH/B7"),
        _row("detail 4/S4.00", "1'-4\"", ["ev4"], field="thickness", location="B7-BH"),
    ]
    [c] = rr.value_conflicts(inv)
    assert set(c["evidenceIds"]) == {"ev3", "ev4"}
    # the plural/abbreviated spellings are one field too
    assert rr.same_field("Footing", "thk", "thickness") and rr.same_field("Footing", "thicknesses", "thickness")


def test_two_names_one_source_records_side_by_side_are_two_measurements():
    """UT Law RFI 001's paid run: section 1/S4.135 prints the "Level 5 Plaza Deck" datum
    (48'-4") AND the "Level 5" datum (48'-0"); section 3 prints only "Level 5". On "Plaza
    deck slab" the two names differ by the element's own words, and were compared."""
    def sec(n, fields, ev):
        return {"checkId": "FL04", "entity": "Plaza deck slab", "location": f"Section {n} at Plaza Deck",
                "source": f"section {n}/S4.135",
                "fields": [{"name": k, "value": v, "state": "supported", "evidenceIds": [ev], "derived": False}
                           for k, v in fields]}
    both = [("Level 5 Plaza Deck elevation", "48' - 4\""), ("Level 5 elevation", "48' - 0\"")]
    inv = [sec(1, both, "ev63"), sec(2, both, "ev64"), sec(3, [("Level 5 elevation", "48' - 0\"")], "ev66")]
    assert rr.value_conflicts(inv) == []
    # without a source that prints both, the same names are still one field (and conflict)
    lone = [sec(2, both[:1], "ev64"), sec(3, [("Level 5 elevation", "48' - 0\"")], "ev66")]
    assert len(rr.value_conflicts(lone)) == 1


@pytest.mark.parametrize("a, b, entity, field_a, field_b", [
    # two DIFFERENT measurements of a two-part element — the stripped names agree, the measurements do not
    ('12"', '8"', "Elevator pit wall and slab", "wall thickness", "slab thickness"),
    ('12"', '8"', "Elevator pit wall and slab", "wall thickness", "thickness"),
    # a minimum and a maximum of one field
    ('8" min', '12" max', "Slab", "thickness", "thickness"),
    # a top and a bottom elevation filed under one field name
    ('T.O.F. -2\'-0"', 'B.O.F. -4\'-0"', "Footing", "elevation", "elevation"),
])
def test_different_measurements_are_never_a_conflict(a, b, entity, field_a, field_b):
    inv = [_row("detail 1", a, ["e1"], entity=entity, field=field_a), _row("detail 2", b, ["e2"], entity=entity, field=field_b)]
    assert rr.value_conflicts(inv) == []


def test_a_bare_elevation_and_an_el_prefixed_one_still_compare():
    inv = [_row("plan", 'EL. 100\'-0"', ["e1"], entity="Footing", field="elevation"),
           _row("detail", '98\'-0"', ["e2"], entity="Footing", field="elevation")]
    assert len(rr.value_conflicts(inv)) == 1


def test_title_synonyms_are_keyed_on_the_librarys_own_names():
    assert ["PAD", "FOOTING"] in rr.element_title_words("Isolated / spread footings")
    assert ["TIE", "BEAM"] in rr.element_title_words("Grade beams")
    assert ["WELD", "PLATE"] in rr.element_title_words("Embed plates & weld plates")
    assert ["ANCHOR", "ROD"] in rr.element_title_words("Anchor bolts")


def test_a_bare_scale_ratio_or_nts_is_a_scale_line():
    for line in ['3/4" = 1\'-0"', '1 1/2" = 1\'-0"', "N.T.S.", "NOT TO SCALE", "SCALE: 1/4\" = 1'-0\""]:
        assert rr._SCALE_LINE.match(line), line
    assert not rr._SCALE_LINE.match('SLAB 8" THICK')


def test_mark_families_do_not_answer_the_wrong_element():
    linked = {"unscheduled_mark": ["Q"]}
    def mark(m):
        return rr.rfi_checks.Finding("unscheduled_mark", m, "high", m, "?", [], facts={"mark": m})
    wall_footings = {"name": "Continuous / strip / wall footings"}
    assert rr.credited(mark("WF-2"), linked, wall_footings) == ["Q"]
    assert rr.credited(mark("W-1"), linked, wall_footings) == []
    for name, answers in (("Bearing / interior concrete walls", True), ("Grouted CMU cells / bond beams (if in scope)", True),
                          ("Foundation / stem / frost walls", False), ("Shear walls / core walls", False),
                          ("Continuous / strip / wall footings", False), ("Columns", False)):
        assert bool(rr.credited(mark("MW-2"), linked, {"name": name})) == answers, name
    assert rr.credited(mark("C-4"), linked, {"name": "Columns"}) == ["Q"]
    assert rr.credited(mark("C-4"), linked, {"name": "Column blockouts / diamonds"}) == []
    assert rr.credited(mark("C-4"), linked, {"name": "Drop panels / shear caps / column capitals"}) == []


def test_merged_details_reads_a_source_naming_several_details():
    assert rr.merged_details("details 3 and 4/S4.00 ELEVATOR PIT DETAIL") == ["3", "4"]
    assert rr.merged_details("3 & 4/S4.00") == ["3", "4"]
    assert rr.merged_details("Sections 2, 5A/S5.10") == ["2", "5A"]
    for one in ["detail 3/S4.00", "S4.00 detail 5", "pier schedule on S2.30-A", "#4 @ 12 and 16", "", None]:
        assert rr.merged_details(one) == [], one


def _ev(eid, page, kind="crop"):
    return rr.Evidence(id=eid, kind=kind, document_id="d", page_number=page, combined_page_number=page,
                       sheet_number="S4.00", side=None, bbox={"x": 1, "y": 1, "width": 9, "height": 9})


def test_a_merged_source_is_asked_again_one_detail_at_a_time_leland_rfi_007():
    # What Sonnet 5.5 returned: details 3 and 4 as ONE entry, so only detail 3's 8" survived.
    inv = [_row("details 3 and 4/S4.00", '8"', ["ev3"]), _row("detail 5/S4.00", "1'-4\"", ["ev5"])]
    assert rr.value_conflicts([inv[0]]) == []  # merged, the disagreement inside it is invisible
    pool = [_ev("ev3", 73), _ev("ev4", 73), _ev("ev5", 73), _ev("ev7", 12), _ev("ev8", 73, kind="text")]
    asked = {}

    def ask(user, shown):
        asked["user"], asked["shown"] = user, [e.id for e in shown]
        return [_row("detail 3/S4.00", '8"', ["ev3"]), _row("detail 4/S4.00", "1'-4\"", ["ev4"])]

    out, note = rr.complete_inventory(inv, pool, ask)
    assert "details 3 and 4/S4.00" in asked["user"] and "ON ITS OWN" in asked["user"]
    assert asked["shown"] == ["ev3", "ev4", "ev5"]  # what it cited + that page's pictures, not other pages or text
    assert sorted(r["source"] for r in out) == ["detail 3/S4.00", "detail 4/S4.00", "detail 5/S4.00"]
    [c] = rr.value_conflicts(out)
    assert 'detail 3/S4.00 gives 8"' in c["issue"] and "gives 1'-4\"" in c["issue"]  # 4 or 5: both print 1'-4"
    assert "read again" in note and "Still merged" not in note


def test_an_unsplit_or_failed_answer_keeps_the_merged_row():
    inv = [_row("details 3 and 4/S4.00", '8"', ["ev3"])]
    pool = [_ev("ev3", 73)]
    same, note = rr.complete_inventory(inv, pool, lambda u, s: [_row("details 3 and 4/S4.00", '8"', ["ev3"])])
    assert same == inv and "Still merged" in note

    def fails(u, s):
        raise rr.StageFailed("discovery", "no JSON")
    same, note = rr.complete_inventory(inv, pool, fails)
    assert same == inv and "not read again" in note
    untouched = [_row("detail 3/S4.00", '8"', ["ev3"])]
    assert rr.complete_inventory(untouched, pool, fails) == (untouched, None)  # nothing merged: no call


def _lengthless(source, ev, entity="Elevator pit slab"):
    return {"checkId": "CE-05-01-Q01", "entity": entity, "location": "BH/B7", "source": source,
            "fields": [{"name": "depth", "value": None, "state": "unknown", "evidenceIds": [ev], "derived": False},
                       {"name": "waterproofing", "value": "WATERPROOFING MEMBRANE", "state": "supported",
                        "evidenceIds": [ev], "derived": False}]}


def test_lengthless_is_a_detail_entry_with_no_printed_length():
    assert rr.lengthless(_lengthless("detail 4/S4.00 ELEVATOR PIT DETAIL", "ev4"))
    assert not rr.lengthless(_row("detail 4/S4.00", "1'-4\"", ["ev4"]))
    # not a drawn detail: a schedule row or a note says nothing about missing thicknesses
    assert not rr.lengthless(_lengthless("pier schedule on S2.30-A", "ev4"))


def test_details_read_without_their_lengths_are_read_again_leland_rfi_007():
    # What the second paid run returned: details 4 and 5 with depth and waterproofing only, detail 3 not at all.
    inv = [_lengthless("detail 4/S4.00 ELEVATOR PIT DETAIL", "ev4"), _lengthless("detail 5/S4.00 ELEVATOR PIT DETAIL", "ev5")]
    assert rr.value_conflicts(inv) == []
    pool = [_ev("ev3", 73), _ev("ev4", 73), _ev("ev5", 73), _ev("ev9", 12)]
    asked = {}

    def ask(user, shown):
        asked["user"], asked["shown"] = user, [e.id for e in shown]
        return [_row("detail 3/S4.00", '8"', ["ev3"]), _row("detail 4/S4.00 ELEVATOR PIT DETAIL", "1'-4\"", ["ev4"])]

    out, note = rr.complete_inventory(inv, pool, ask)
    assert "record no printed length" in asked["user"] and "left out" in asked["user"]
    assert asked["shown"] == ["ev3", "ev4", "ev5"]
    sources = sorted(r["source"] for r in out)
    assert sources == ["detail 3/S4.00", "detail 4/S4.00 ELEVATOR PIT DETAIL", "detail 5/S4.00 ELEVATOR PIT DETAIL"]
    assert "1 entr(ies) added, 1 re-read" in note
    [c] = rr.value_conflicts(out)
    assert 'detail 3/S4.00 gives 8"' in c["issue"] and "gives 1'-4\"" in c["issue"]


def test_an_entry_with_lengths_is_never_replaced_by_a_re_read():
    inv = [_row("detail 4/S4.00", "1'-4\"", ["ev4"]), _lengthless("detail 5/S4.00", "ev5")]
    out, _ = rr.complete_inventory(inv, [_ev("ev4", 73), _ev("ev5", 73)],
                                   lambda u, s: [_row("detail 4/S4.00", '9"', ["ev4"])])
    assert [f["value"] for r in out for f in r["fields"] if r["source"] == "detail 4/S4.00"] == ["1'-4\""]


def test_element_title_words_match_the_shared_fixture_the_planner_reads():
    import json
    from pathlib import Path
    fixture = json.loads((Path(__file__).resolve().parents[2] / "packages/shared/fixtures/element-title-words.json").read_text())
    for case in fixture["cases"]:
        assert rr.element_title_words(case["name"]) == case["words"], case["name"]


def test_a_value_opened_with_an_escaped_quote_does_not_cost_a_whole_retry():
    # Sonnet 5.5 on a Leland discovery reply: "confidence":\"medium" — one character, a 137k-token retry.
    raw = '{"observations": [{"checkId": "Q1", "statement": "T.O.C. is SEE PLAN", "confidence":\\"medium"}], "x": [\\"a"]}'
    assert rr.parse_json_object(raw) == {"observations": [{"checkId": "Q1", "statement": "T.O.C. is SEE PLAN",
                                                           "confidence": "medium"}], "x": ["a"]}
    # Both slips in one reply, and an escaped quote INSIDE a valid string is left alone.
    assert rr.parse_json_object('{"a": \\"1\'-4" wall"}') == {"a": "1'-4\" wall"}
    assert rr.parse_json_object('{"a": "size: \\"14 x 30\\""}') == {"a": 'size: "14 x 30"'}


def test_an_unescaped_inch_mark_does_not_cost_a_whole_retry():
    # The third paid run's discovery reply, valid but for one inch mark inside a string.
    raw = '{"observations":[{"statement":"Level B2 is -23\'-0" on the S2.30-B datum list, 5" THICK SLAB"}],' \
          '"inventory":[{"fields":[{"value":"1\'-4"","state":"supported"},{"value":"8"","state":"supported"}]}]}'
    d = rr.parse_json_object(raw)
    assert d["observations"][0]["statement"] == "Level B2 is -23'-0\" on the S2.30-B datum list, 5\" THICK SLAB"
    assert [f["value"] for f in d["inventory"][0]["fields"]] == ["1'-4\"", '8"']
    # valid JSON is read as is, and a reply with no object is still None
    assert rr.parse_json_object('{"value": "12", "n": 3}') == {"value": "12", "n": 3}
    assert rr.parse_json_object("no json here") is None


def test_an_inch_mark_before_a_comma_does_not_cost_a_whole_retry():
    # 2 Nov, Leland: `-4'-0", 8" CMU` — the quote after 0 sits before a comma, so it looks like the
    # end of the string to any pattern; the retry that replaced this reply lost its reading of detail 10.
    raw = ('{"observations":[{"statement":"Printed values: T.O.WALL 2\'-0" VFY W/ ARCH, T.O.WALL -4\'-0", '
           '8" CMU wall above","confidence":"high"}],"gaps":[]}')
    d = rr.parse_json_object(raw)
    assert d["observations"][0]["statement"] == ("Printed values: T.O.WALL 2'-0\" VFY W/ ARCH, T.O.WALL -4'-0\", "
                                                  '8" CMU wall above')
    assert d["observations"][0]["confidence"] == "high" and d["gaps"] == []
    # A break that is not an inch mark is still a reply to retry, never a guess.
    assert rr.parse_json_object('{"a": "x" "b": "y"}') is None


def test_a_bare_word_value_does_not_cost_a_whole_retry():
    # The fourth paid run: "confidence":medium, beside an inch mark in the same reply.
    raw = '{"observations":[{"statement":"~20" thick wall","confidence":medium},' \
          '{"statement":"x","confidence": high }],"flag":true,"none":null}'
    d = rr.parse_json_object(raw)
    assert [o["confidence"] for o in d["observations"]] == ["medium", "high"]
    assert d["observations"][0]["statement"] == '~20" thick wall' and d["flag"] is True and d["none"] is None
    # a colon-word inside a string is never quoted into it
    assert rr.parse_json_object('{"note": "grade: medium, see S1", "c": low}') == {"note": "grade: medium, see S1", "c": "low"}


# --- one place: details a plan cuts at the same spot (Leland RFI 007) ----------------


def _sym(detail, x, y, sheet="S4.00"):
    """A section symbol as words: the number centred just above the sheet."""
    return [(x - 3, y - 15, x + 3, y - 5, detail, (x - 3, y - 15, x + 3, y - 5)),
            (x - 12, y, x + 12, y + 10, sheet, (x - 12, y, x + 12, y + 10))]


def _pit_values():
    return [{"source": "detail 5/S4.00", "value": "1'-4\"", "inches": 16, "evidenceIds": ["ev5"]},
            {"source": "detail 4/S4.00", "value": "1'-4\"", "inches": 16, "evidenceIds": ["ev4"]},
            {"source": "detail 3/S4.00", "value": '8"', "inches": 8, "evidenceIds": ["ev3"]}]


def test_a_section_symbol_is_a_number_over_its_sheet():
    words = _sym("3", 100, 100) + _sym("4", 100, 180)
    words += [(300, 100, 324, 110, "S4.00", (300, 100, 324, 110)), (330, 100, 336, 110, "7", (330, 100, 336, 110))]
    words += _sym("9", 500, 100, sheet="S4.01")
    assert sorted(c["detail"] for c in rr.section_callouts(words, "S4.00")) == ["3", "4"]
    assert rr.detail_ref("detail 3/S4.00") == ("3", "S4.00") and rr.detail_ref("S4.00 detail 3") is None


def test_two_differing_details_cut_at_one_place_are_found_and_far_ones_are_not():
    near = {("d", 97): rr.section_callouts(_sym("3", 1205, 889) + _sym("4", 1205, 808) + _sym("5", 850, 990), "S4.00")}
    found = rr.cut_together(_pit_values(), near)
    assert (found["a"]["source"], found["b"]["source"]) == ("detail 4/S4.00", "detail 3/S4.00")
    assert round(found["distance"]) == 81
    # detail 5 also differs from 3, but it is cut 370pt away: a different place
    far = {("d", 97): rr.section_callouts(_sym("3", 1205, 889) + _sym("5", 850, 990), "S4.00")}
    assert rr.cut_together(_pit_values(), far) is None
    # 4 and 5 are together but agree: nothing to ask
    same = {("d", 96): rr.section_callouts(_sym("4", 100, 100) + _sym("5", 150, 100), "S4.00")}
    assert rr.cut_together(_pit_values(), same) is None


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_section_symbols_read_on_a_rotated_sheet(rotation):
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    page.set_rotation(rotation)  # drawn to read upright on screen, as a rotated CAD sheet is
    for detail, y in (("3", 200), ("4", 280)):
        page.insert_text(fitz.Point(300, y - 6) * page.derotation_matrix, detail, fontsize=8, rotate=rotation)
        page.insert_text(fitz.Point(291, y + 8) * page.derotation_matrix, "S4.00", fontsize=8, rotate=rotation)
    calls = rr.section_callouts(rr.display_words(page), "S4.00")
    assert sorted(c["detail"] for c in calls) == ["3", "4"], rotation
    # the stored box is the unrotated one: the word "S4.00" is inside it
    clip = [w[4] for w in page.get_text("words", clip=calls[0]["rect"])]
    assert "S4.00" in clip


def test_only_a_different_condition_rejection_is_reconsidered():
    assert rr.says_different_condition({"decision": "reject", "basis": "different_condition", "reason": "x"})
    assert rr.says_different_condition({"decision": "reject", "basis": "other", "reason": "separate details"})
    assert not rr.says_different_condition({"decision": "reject", "basis": "not_visible", "reason": "different"})
    assert not rr.says_different_condition({"decision": "keep", "basis": "different_condition"})


def _pit_conflict():
    inv = [_row(f"detail {d}/S4.00", v, [f"ev{d}"], location=f"S4.00 detail {d}")
           for d, v in ((5, "1'-4\""), (4, "1'-4\""), (3, '8"'))]
    [c] = rr.value_conflicts(inv)
    return c


def test_a_plan_cutting_both_details_at_one_place_keeps_the_conflict_and_it_passes_the_guard():
    c = _pit_conflict()
    assert [v["source"] for v in c["values"]] == ["detail 5/S4.00", "detail 4/S4.00", "detail 3/S4.00"]
    rejected = {"decision": "reject", "basis": "different_condition", "reason": "Each is a separate detail",
                "subject": "", "question": "", "why": "", "priority": "normal", "confidence": "medium"}
    calls = rr.section_callouts(_sym("3", 1205, 889) + _sym("4", 1205, 808), "S4.00")
    read = lambda project, sheets: ({("doc", 97): calls}, {("doc", 97): {"combined": 97, "sheet": "S8.13"}})
    moved, kept, plan = rr.one_place("p", c, rejected, "ev90", read=read)
    assert kept["decision"] == "keep" and kept["confidence"] == "medium"
    assert plan.sheet_number == "S8.13" and plan.page_number == 97 and plan.bbox["height"] > 81
    assert set(moved["evidenceIds"]) == {"ev4", "ev3", "ev90"}
    assert "detail 4/S4.00 gives 1'-4\"" in moved["issue"] and "detail 3/S4.00 gives 8\"" in moved["issue"]
    assert "S8.13" in kept["question"]
    ev = {e: rr.Evidence(id=e, kind="crop", document_id="doc", page_number=73, combined_page_number=73,
                         sheet_number="S4.00", side=None, bbox={"x": 1, "y": 1, "width": 9, "height": 9})
          for e in ("ev3", "ev4")}
    ev["ev90"] = plan
    assert rr.guard(moved, kept, ev, []) is None
    # no plan cuts them together, a not-visible rejection, or a model-proposed conflict: no change
    nothing = lambda project, sheets: ({}, {})
    assert rr.one_place("p", c, rejected, "ev90", read=nothing) is None
    assert rr.one_place("p", c, dict(rejected, basis="not_visible"), "ev90", read=read) is None
    assert rr.one_place("p", dict(c, fromValues=False), rejected, "ev90", read=read) is None

    def broken(project, sheets):
        raise OSError("download failed")
    assert rr.one_place("p", c, rejected, "ev90", read=broken) is None


# --- the plan callouts of a deferred value (Leland RFI 009) ---------------------------


def _cited(eid, sheet, kind="text", doc="str", page=78):
    return rr.Evidence(id=eid, kind=kind, document_id=doc, page_number=page, combined_page_number=page,
                       sheet_number=sheet, side=None, bbox={"x": 0, "y": 0, "width": 10, "height": 10}, text="x")


def _calls(*items):
    return [{"detail": d, "sheet": s, "x": 0, "y": 0, "rect": (1, 2, 11, 12), "form": "stacked"} for d, s in items]


def test_a_kept_deferral_finding_gets_where_the_plans_call_its_details_out():
    evidence = {"ev34": _cited("ev34", "S4.10"), "ev35": _cited("ev35", "S4.01", page=74)}
    problem = {"checkId": "CE-04-12-Q02", "kind": "missing", "element": "Retaining wall top of concrete",
               "issue": 'The details give T.O.C. as "SEE PLAN".', "why": "", "evidenceIds": ["ev35", "ev34"]}
    found = {("str", 26): _calls(("10", "S4.10"), ("7", "S4.01"), ("13", "S4.10")),   # S2.31-A, read by the review
             ("str", 30): _calls(("10", "S4.10"), ("10", "S4.10")),                    # S2.32-A, not read
             ("str", 90): _calls(("99", "S4.10"))}                                     # a detail that defers nothing
    info = {("str", 26): {"combined": 26, "sheet": "S2.31-A"}, ("str", 30): {"combined": 30, "sheet": "S2.32-A"},
            ("str", 90): {"combined": 90, "sheet": "S9.00"}}
    deferred = lambda project, ev: {"S4.10": {"10", "13"}, "S4.01": {"7"}}[ev.sheet_number]
    out = rr.with_callout_context("p", problem, evidence, {("str", 26)}, read=lambda p, s: (found, info), deferred=deferred)
    added = [evidence[e] for e in out["evidenceIds"][2:]]
    assert [(e.kind, e.sheet_number) for e in added] == [("callout", "S2.31-A"), ("callout", "S2.32-A"), ("callout", "S2.31-A")]
    assert all(e.as_candidate_evidence(None)["role"] == "context" for e in added)
    assert out["evidenceIds"][:2] == ["ev35", "ev34"] and problem["evidenceIds"] == ["ev35", "ev34"]  # not mutated
    # A callout is never a finding's only support.
    assert rr.guard(dict(problem, evidenceIds=[added[0].id]), {"subject": "x", "question": "y"}, evidence, []) is not None


def test_a_problem_not_about_a_deferral_or_with_no_callout_is_unchanged():
    evidence = {"ev34": _cited("ev34", "S4.10")}
    problem = {"checkId": "X", "kind": "missing", "element": "wall", "issue": "The wall has no reinforcement.",
               "why": "", "evidenceIds": ["ev34"]}
    never = lambda *a: (_ for _ in ()).throw(AssertionError("must not read"))
    assert rr.with_callout_context("p", problem, evidence, set(), read=never, deferred=never) is problem
    deferral = dict(problem, issue='T.O.C. "SEE PLAN"')
    assert rr.with_callout_context("p", deferral, evidence, set(), read=lambda p, s: ({}, {}),
                                   deferred=lambda p, ev: {"10"}) is deferral


# --- absences discovery recorded and reasoning dropped (Leland RFI 002) --------------

# The paid run's own observations, verbatim where it matters.
RFI_002_OBSERVATIONS = [
    {"checkId": "F04", "element": "Drilled piers P30-12, P30-18", "location": "Corner of foundation wall",
     "statement": "Piers are drawn as circles with a gray square cap. They sit at a wall corner and along the wall line. "
                  "The plan gives no grid-referenced offsets for these piers in the crops.", "evidenceIds": ["ev66", "ev55"]},
    {"checkId": "Q-wall", "element": "Pier at wall corner", "location": "",
     "statement": "At the wall corner the pier circle and cap are drawn centred on or offset from the wall edge. "
                  "The crops show no dimension for the pier centre.", "evidenceIds": ["ev66", "ev72"]},
    {"checkId": "CE-03-01-Q05", "element": "", "location": "",
     "statement": "Some piers have dimensions to grid. Many piers in the crops have no dimension, and the grids are skewed.",
     "evidenceIds": ["ev55", "ev58"]},
    {"checkId": "CE-03-01-Q02", "element": "", "location": "",
     "statement": "The schedule gives shaft diameter only. Bell diameter and angle are not given in the schedule.",
     "evidenceIds": ["ev12"]},
    {"checkId": "CE-03-01-Q04", "element": "", "location": "",
     "statement": "Full or partial cage length is not stated.", "evidenceIds": ["ev12"]},
    {"checkId": "CE-03-01-Q07", "element": "", "location": "",
     "statement": "No rock socket length is stated.", "evidenceIds": ["ev22"]},
    {"checkId": "CE-03-01-Q03", "element": "", "location": "",
     "statement": "Top of pier is (-26'-2\" TYP UNO) on the plan legend.", "evidenceIds": ["ev12"]},
]


def test_recorded_absences_of_placement_become_candidates_for_questions_nobody_proposed():
    got = rr.unclaimed_absences(RFI_002_OBSERVATIONS, [{"checkId": "CE-03-01-Q07", "issue": "Rock socket length is not stated."}])
    # Placement first, all three location questions; the bell diameter waits for a free slot.
    assert [c["checkId"] for c in got] == ["CE-03-01-Q05", "F04", "Q-wall"]
    first = got[0]
    assert first["kind"] == "missing" and first["confidence"] == "low" and first["fromObservations"]
    assert first["evidenceIds"] == ["ev55", "ev58"] and "no dimension" in first["issue"]
    # A gap a proposal already covers stays with that proposal; no geometry, no candidate.
    covered = [{"checkId": "F04", "issue": "Piers at the wall have no grid-referenced offsets and no centre dimension."},
               {"checkId": "Q-wall", "issue": "Many piers have no dimension to the skewed grids."},
               {"checkId": "CE-03-01-Q02", "issue": "Bell diameter and angle are not given in the schedule."}]
    assert rr.unclaimed_absences(RFI_002_OBSERVATIONS, covered) == []
    # An observation citing nothing cannot become a finding.
    assert rr.unclaimed_absences([dict(RFI_002_OBSERVATIONS[0], evidenceIds=[])], []) == []


def test_an_absence_is_dropped_only_by_a_proposal_about_the_same_gap():
    """Victaulic RFI 005: the base plate size was observed missing under the same
    question that raised only the piers' HOLD status, and was dropped with it."""
    seen = [{"checkId": "CE-04-10-Q02", "element": "Pier P1", "location": "S3.5",
             "statement": "P1 is dimensioned 2'-2\" by 2'-5\" with a base plate drawn inside. Plate size and edge "
                          "clearance are not given.", "evidenceIds": ["ev49"]}]
    hold = [{"checkId": "CE-04-10-Q02", "issue": "Piers P1 and P2 are marked HOLD; no pier schedule backs them up."}]
    got = rr.unclaimed_absences(seen, hold)
    assert [c["checkId"] for c in got] == ["CE-04-10-Q02"] and "Plate size" in got[0]["issue"]
    plate = [{"checkId": "CE-04-10-Q05", "issue": "The base plate size and edge clearance are not shown."}]
    assert rr.unclaimed_absences(seen, plate) == []
    # "Not separately dimensioned" is an absence too (Leland RFI 002's observation).
    apart = [dict(seen[0], statement="Under the wall at the P30-12 pier, the pier centre is not separately dimensioned.")]
    assert [c["checkId"] for c in rr.unclaimed_absences(apart, [])] == ["CE-04-10-Q02"]
    # A plural is not a second shared word, and "show" is no word at all: "top of pier" and
    # "pier bells not shown" do not cover the pier centre under the wall (Leland RFI 002, run 2).
    wall = [dict(seen[0], checkId="CE-03-01-Q05", statement="Where a pier sits under a wall, the plan crops show "
                 "it drawn on the wall, and the pier centre is not dimensioned.")]
    others = [{"checkId": "CE-03-01-Q03", "element": "Drilled piers", "issue": "Top of pier is given, but no tip elevation."},
              {"checkId": "CE-03-01-Q02", "element": "Drilled pier bells", "issue": "No bell diameter is shown."}]
    assert [c["checkId"] for c in rr.unclaimed_absences(wall, others)] == ["CE-03-01-Q05"]
    # Not legible is not absent: the reading failed, which says nothing about the drawing.
    assert rr.unclaimed_absences([dict(seen[0], statement="Base plate dimensions are not legible.")], hold) == []


def test_a_detail_nothing_points_to_is_asked_about_not_passed():
    """Navy tower bidder Q25: discovery wrote that A-424 has no callout to the A-541 stair
    details, and the callout question ended "no issue"."""
    stair = {"checkId": "CE-09-02-U-07", "element": "Stair section callouts", "location": "A-424", "evidenceIds": ["ev49"],
             "statement": "A-424 callouts to A1 and A2 on A-543 correspond to titled details. No callout on A-424 to the "
                          "A-541 pan stair details C3, A2 or A4 is seen."}
    fill = [{"checkId": "CE-09-02-Q01", "element": "Concrete fill in metal pan stair treads", "issue": "A-541 stair details give no trade for the fill."}]
    [got] = rr.unclaimed_absences([stair], fill)
    assert got["checkId"] == "CE-09-02-U-07" and "where that detail applies" in got["why"] and got["confidence"] == "low"
    # Two more real bidder questions, in discovery's own words (Madison 9358 Q5, 9502 Q13).
    for said in ("The hold down anchor 2/S8.10 has no referencing symbol found in the set.",
                 'C600 has a "6\" BOX CURB" detail. No C301 callout uses it.',
                 "C301 has no callout pointing to the box curb.",
                 'C600 has a \'6" BOX CURB\' detail. No box curb callout was seen on the C301 site plan.',
                 "The C301 curb callouts carry no detail number or sheet reference."):
        assert len(rr.unclaimed_absences([dict(stair, statement=said)], fill)) == 1, said
    # A proposal about the callout covers it; callouts that resolve say nothing is missing.
    assert rr.unclaimed_absences([stair], [{"checkId": "X", "issue": "A-424 has no callout to the A-541 stair details."}]) == []
    # One that only mentions callouts does not (9502's curb review asked about curb height).
    assert len(rr.unclaimed_absences([stair], [{"checkId": "X", "issue": "C301 callouts give only curb type and width."}])) == 1
    # Nor does one about ANOTHER detail's callout: Q13's second paid run, in both stages' own words.
    box = {"checkId": "CE-10-02-U-07", "element": '6" box curb detail', "location": "C600", "evidenceIds": ["ev52", "ev61"],
           "statement": "C600 has a '6\" BOX CURB' detail. No box curb callout was seen on the C301 site plan."}
    curbs = [{"checkId": "CE-10-02-U-07", "element": "18\" curb and gutter callouts", "issue": "C301 calls out 18\" mountable, 18\" reject and "
              "18\" standard curb and gutter with no detail references. The only 18\" detail identified on C601 by these names is titled "
              "'18\" REJECT MOUNTABLE CONCRETE CURB & GUTTER'. No C600 or C601 detail is titled 18\" standard curb and gutter."}]
    assert [c["element"] for c in rr.unclaimed_absences([box], curbs)] == ['6" box curb detail']
    assert rr.unclaimed_absences([box], [{"checkId": "X", "issue": "The box curb detail on C600 has no callout on C301."}]) == []
    for fine in ("A3/S-312 refers to D4/S-512, which exists.", "The code check found no missing referenced sheet or detail.",
                 "No revision symbol is shown."):
        assert rr.unclaimed_absences([dict(stair, statement=fine)], []) == [], fine
    # It takes no slot from the absences already sent, and comes after them.
    got = rr.unclaimed_absences([stair, *RFI_002_OBSERVATIONS], [])
    assert [c["checkId"] for c in got] == ["CE-03-01-Q05", "F04", "Q-wall", "CE-09-02-U-07"]


def test_a_callout_gap_the_app_measured_is_asked_whatever_words_discovery_used():
    """Navy tower bidder Q25, the 25 Dec paid run, in discovery's own words: no pattern matched and it was dropped."""
    seen = {"checkId": "CE-09-02-U-07", "element": "metal pan stair details A2, A4, C3 on A-541", "location": "A-424 and A-543",
            "statement": "The server's callout index found A2, A4 and C3 of A-541 called out on A-403 and not on A-424 or A-543. "
                         "The A-424 sheet shows stair callouts to A-542, A-543 and A-544.", "evidenceIds": ["ev74", "ev49"]}
    measured = {"A-541": ["A-424", "A-543"]}
    [got] = rr.unclaimed_absences([seen], [], measured, "metal pan stairs")
    claim = "No callout to the A-541 details for metal pan stairs was found on A-424 or A-543."
    assert got["issue"].startswith(claim) and "where that detail applies" in got["why"]
    # The rejection that lost it twice is overruled, and the question it becomes is the app's own sentence.
    reject = {"decision": "reject", "basis": "other", "answeredBy": [], "reason": "A-424 calls out details on A-543 and A-544."}
    assert rr.called_elsewhere(reject, got, measured)
    assert rr.kept_for_callout(got, reject)["question"].startswith(claim)
    # Not measured, already asked, a sheet that does not draw it, or no gap noted: nothing.
    assert rr.unclaimed_absences([seen], []) == []
    assert rr.unclaimed_absences([seen], [{"checkId": "X", "element": "metal pan stairs", "issue": claim}], measured, "metal pan stairs") == []
    for fine in ("S201 does not show a frost wall, and 1/S800 is not called out there.", "S201 calls out 1/S800.", "S800 is a detail sheet."):
        assert rr.unclaimed_absences([dict(seen, statement=fine)], [], {"S800": ["S201"]}) == [], fine


# --- a placement claim is judged on the run's close-ups of its sheet (Leland RFI 002) ------


def _shot(eid, kind, page, w, h):
    return rr.Evidence(id=eid, kind=kind, document_id="str", page_number=page, combined_page_number=page,
                       sheet_number=f"S{page}", side=None, bbox={"x": 0, "y": 0, "width": w, "height": h})


def test_a_placement_claim_is_shown_the_largest_closeups_of_the_sheets_it_cites():
    evidence = {e.id: e for e in (
        _shot("ev72", "crop", 25, 108, 108), _shot("ev76", "crop", 25, 108, 108),   # cited, S2.30-B
        _shot("ev58", "crop", 25, 1152, 864),                                       # the core, uncited
        _shot("ev59", "crop", 25, 300, 300), _shot("ev60", "crop", 25, 200, 200),   # smaller uncited
        _shot("ev55", "page", 24, 3456, 2592),                                      # cited whole sheet
        _shot("ev56", "crop", 24, 3444, 411),
        _shot("ev90", "crop", 30, 2000, 2000),                                      # a sheet it never cites
    )}
    claim = {"kind": "missing", "element": "Drilled pier", "issue": "Pier centre is not dimensioned to the wall.",
             "evidenceIds": ["ev72", "ev76", "ev55"]}
    out = rr.with_sheet_closeups(claim, evidence)
    assert out["evidenceIds"] == ["ev72", "ev76", "ev55", "ev56", "ev58", "ev59"]
    assert claim["evidenceIds"] == ["ev72", "ev76", "ev55"]  # not mutated
    # Not a placement claim, or not a missing/ambiguity one: unchanged.
    assert rr.with_sheet_closeups(dict(claim, issue="No load test is specified."), evidence)["evidenceIds"] == claim["evidenceIds"]
    assert rr.with_sheet_closeups(dict(claim, kind="conflict"), evidence)["evidenceIds"] == claim["evidenceIds"]


def test_a_question_may_name_a_sheet_the_review_read_but_not_one_it_did_not():
    # Victaulic S1.1A: a kept bearing-pressure conflict cited S0.1 and S1.0 and asked
    # which value governs "the foundation shown on S1.1A" — the sheet under review.
    def e(eid, sheet, text):
        page = {"S0.1": 35, "S1.0": 38, "S1.1A": 39}[sheet]
        return rr.Evidence(id=eid, kind="text", document_id="d", page_number=page, combined_page_number=page,
                           sheet_number=sheet, side=None, bbox=None, text=text)
    ev = {"ev11": e("ev11", "S0.1", "MINIMUM SOIL BEARING CAPACITY 2,500 PSF"),
          "ev16": e("ev16", "S1.0", "ALLOWABLE BEARING 2000 PSF (ASSUMED)"),
          "ev1": e("ev1", "S1.1A", "FOUNDATION PLAN")}
    c = {"checkId": "CE-04-01-Q07", "kind": "conflict", "evidenceIds": ["ev11", "ev16"], "element": "Soil bearing"}
    asked = {"subject": "Bearing 2000 vs 2500 psf",
             "question": "S0.1 says 2500 psf and S1.0 says 2000 psf. Which governs the footings on S1.1A?"}
    assert rr.guard(c, asked, ev, []) is None
    assert rr.guard(c, dict(asked, question=asked["question"].replace("S1.1A", "S1.1B")), ev, []) is not None
    assert rr.guard(c, dict(asked, question=asked["question"] + " Is it 3000 psf?"), ev, []) is not None


def _drawn_text_plan(rotation=0):
    """A sheet with no text layer: a dense knot of linework in one area, a
    little elsewhere, and a block of glyph-sized strokes (drawn lettering)."""
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=3456, height=2592) if rotation in (0, 180) else doc.new_page(width=2592, height=3456)
    page.set_rotation(rotation)
    to_page = page.derotation_matrix  # display space -> the page's own space
    shape = page.new_shape()

    def line(x0, y0, x1, y1):
        shape.draw_line(fitz.Point(x0, y0) * to_page, fitz.Point(x1, y1) * to_page)

    for i in range(60):  # the knot: footing walls and steps, upper left in display space
        line(500 + (i % 10) * 60, 400 + (i // 10) * 60, 540 + (i % 10) * 60, 400 + (i // 10) * 60)
    for i in range(6):  # scattered linework
        line(2600 + i * 100, 1800, 2640 + i * 100, 1800)
    for i in range(400):  # drawn lettering in the notes: strokes shorter than DRAWING_STROKE_MIN_PT
        line(2900 + (i % 40) * 10, 200 + (i // 40) * 12, 2906 + (i % 40) * 10, 200 + (i // 40) * 12)
    shape.finish(color=(0, 0, 0))
    shape.commit()
    return doc, page


def test_a_drawn_text_sheet_gets_its_close_ups_where_it_is_drawn():
    # Victaulic S1.1A: no text layer, its one close-up went to the notes and the
    # footing step the client clouded (RFI 003) was only seen whole at ~45 DPI.
    import fitz
    for rotation in (0, 90):
        doc, page = _drawn_text_plan(rotation)
        first, second = rr.drawing_regions(page, 2)
        knot = fitz.Point(800, 550) * page.derotation_matrix  # the knot's middle, in the stored frame
        assert first.contains(knot), rotation
        shown = fitz.Rect(first * page.rotation_matrix).normalize()
        assert shown.width < page.rect.width / 2 and shown.height < page.rect.height / 2  # a close-up
        assert (first & second).get_area() <= 0.25 * first.get_area()
        # Lettering is not linework: no window is spent on the notes block.
        notes = fitz.Point(3100, 220) * page.derotation_matrix
        assert not any(r.contains(notes) for r in (first, second)), rotation
        # What is already shown is not shown twice.
        [after] = rr.drawing_regions(page, 1, taken=[first])
        assert after != first and (after & first).get_area() <= 0.25 * first.get_area()
        # A box nearly the size of the sheet is no close-up and blocks nothing.
        assert rr.drawing_regions(page, 1, taken=[rr._unrotated_rect(page)])[0] == first
        assert rr.drawing_regions(page, 0) == []


def test_drawing_slots_become_drawing_close_ups_and_text_pieces_stay():
    doc, page = _drawn_text_plan()
    note = {"chunkId": "c1", "bbox": {"x": 2900, "y": 190, "width": 400, "height": 130}}
    scope = {"pages": [{"pageId": "p1", "documentId": "d1", "pageNumber": 1, "sheetNumber": "S1.1A", "visual": True,
                        "crops": [note, {"chunkId": "drawing:1", "bbox": None, "drawing": True},
                                  {"chunkId": "drawing:2", "bbox": None, "drawing": True}]}]}
    items = rr.image_evidence(scope, lambda d, n: page, start=1)
    crops = [e for e in items if e.kind == "crop"]
    assert len(crops) == 3  # as many images as the plan priced
    assert crops[0].chunk_id == "c1"
    import fitz
    knot = fitz.Point(800, 550)
    assert any(fitz.Rect(c.bbox["x"], c.bbox["y"], c.bbox["x"] + c.bbox["width"], c.bbox["y"] + c.bbox["height"]).contains(knot)
               for c in crops[1:])


def test_a_callout_on_another_sheet_does_not_settle_which_detail_applies_here():
    """The paid navy-tower stairs run, bidder Q25: the missing callout was proposed, and set aside on this reason."""
    problem = {"element": "metal pan stair details A2, A4, C3 on A-541", "location": "A-424", "why": "Seen once.",
               "issue": "No callout to A2, A4 or C3 of A-541 was found on A-424. The server index reports they are called out on A-403."}
    said = lambda reason: {"decision": "reject", "basis": "other", "answeredBy": [], "reason": reason, "subject": "", "question": ""}
    reason = ("The cited server index states that A2, A4 and C3 of A-541 are called out on A-403, so the details are not orphaned. "
              "Not repeating those callouts on A-424 is not by itself a gap.")
    assert rr.called_elsewhere(said(reason), problem)
    kept = rr.kept_for_callout(problem, said(reason))
    assert (kept["decision"], kept["confidence"]) == ("keep", "low")
    assert kept["question"] == "No callout to A2, A4 or C3 of A-541 was found on A-424. Please confirm which details apply there."

    # An answer about the sheet itself, a duplicate, or another kind of problem stands.
    for stands in ("A-424 calls out A1/A-543 for this stair; A2 is called out on A-403.", "They are called out on A-424 at the landing.",
                   "Duplicate of problem 2; called out on A-403.", "The specifications govern; called out on A-403.", "The stair is typical."):
        assert not rr.called_elsewhere(said(stands), problem), stands
    assert not rr.called_elsewhere(said(reason), dict(problem, issue="The pan stair fill thickness is not given."))
    assert not rr.called_elsewhere(dict(said(reason), decision="keep"), problem)


def test_a_callout_gap_the_app_measured_is_not_settled_by_other_details():
    """The next paid stairs run, bidder Q25 again: set aside on the details A-424 does call out, wall and
    slab edges at the stair. The app had read every sheet's callouts, so the wording does not decide."""
    problem = {"element": "Stair section callouts", "location": "A-424", "why": "",
               "issue": "A-424 callouts point to details on A-542, A-543 and A-544. No callout to the pan stair details A2, A4 or C3 on "
                        "A-541 was found on A-424; the server index reports those are called out on A-403."}
    said = lambda reason: {"decision": "reject", "basis": "other", "answeredBy": [], "reason": reason, "subject": "", "question": ""}
    reason = ("A-424 calls out details on A-543 and A-544 at the stair, including B3/A-543 at the landing, and A-543 carries steel pan "
              "stair construction. The evidence does not show that the A-541 details are needed at this stair.")
    measured = {"A-541": ["A-424"]}
    assert rr.called_elsewhere(said(reason), problem, measured)
    assert rr.kept_for_callout(problem, said(reason))["confidence"] == "low"
    # A detail drawn on another sheet than the claim names says where it is drawn.
    box = {"element": '6" box curb detail', "location": "C600", "issue": "C600 has a detail. No box curb callout was seen on the C301 site plan."}
    assert rr.kept_for_callout(box, said("It might be used on sheets not shown."))["question"] == (
        "No box curb callout was seen on the C301 site plan (C600). Please confirm which details apply there, or that this detail is not used.")
    # Not measured, or measured for other sheets: the reason stands as before.
    assert not rr.called_elsewhere(said(reason), problem) and not rr.called_elsewhere(said(reason), problem, {"A-541": ["A-301"]})
    for stands in ("A-424 calls out C3/A-541 at the top landing.", "They are called out on A-424 at the landing.",
                   "A-424 does not show a metal pan stair.", "Duplicate of problem 2.", "The specifications govern."):
        assert not rr.called_elsewhere(said(stands), problem, measured), stands
