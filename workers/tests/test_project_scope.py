"""Settings → Project scope in the review: an RFI about work the contractor does not build is never raised."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import rfi_review  # noqa: E402
from generated import RFI_SCOPE_TOPICS  # noqa: E402


def test_a_problem_about_rebar_is_out_of_scope_and_one_that_only_mentions_it_is_not():
    out = ["rebar"]
    about = lambda element, issue: rfi_review.out_of_scope_topic({"element": element, "issue": issue}, out)  # noqa: E731
    # The client's case: a beam schedule with no bars.
    assert about("Beam B1", "The beam schedule gives no bottom bars or stirrups for B1.") == "Rebar detailing"
    assert about("Grade beam GB-2", "Top and bottom reinforcement is not specified.") == "Rebar detailing"
    # In scope: the size and place of reinforced concrete, and a dowel named after the first sentence.
    assert about("Reinforced concrete wall", "Wall thickness is not given.") is None
    assert about("Retaining wall T.O.C.", "T.O.C. is SEE PLAN and the plan gives none. Dowels per schedule.") is None
    assert about("Column C-30", "Column C-30 is not located to the grid.") is None
    # A mark with no row is about the mark, whatever the schedule is called (navy tower S-110, wall W3);
    # the bars in that schedule are still rebar.
    assert about("CMU wall mark W3", "Walls are tagged W3, but the Masonry Wall Reinforcing Schedule on that sheet "
                                     "shows rows for W1 and W2 only.") is None
    assert about("CMU wall W1", "The Masonry Wall Reinforcing Schedule gives W1 #5 at 24\" and the section #5 at 32\".") == "Rebar detailing"
    assert about("Beam B7", "The beam reinforcing schedule has no row for the stirrups of B7.") == "Rebar detailing"
    # Nothing held out of scope: nothing is.
    assert rfi_review.out_of_scope_topic({"element": "Beam B1", "issue": "No bottom bars."}, []) is None


def test_the_prompts_name_the_scope_only_when_a_project_sets_one():
    assert "<out_of_scope>" in rfi_review.reasoning_system(["C01"], None, ["rebar"])
    assert "<out_of_scope>" in rfi_review.verification_system(["rebar"])
    assert "<out_of_scope>" not in rfi_review.reasoning_system(["C01"]) + rfi_review.verification_system()
    assert "Rebar detailing" in rfi_review.out_of_scope_block(["rebar"])


def test_the_topics_are_the_shared_ones():
    assert [t["id"] for t in RFI_SCOPE_TOPICS] == ["rebar", "interiors"]
    assert RFI_SCOPE_TOPICS[0]["categories"] == ["Reinforcement"]


def test_a_casework_sheet_is_out_of_scope_by_its_title_and_a_concrete_sheet_never_is():
    rows = [("d", 1, "INTERIOR ELEVATIONS & DETAILS"),  # Victaulic A5.1
            ("d", 2, "MISC. INTERIOR DETAILS - MILLWORK"),
            ("d", 3, "FOUNDATION PLAN AREA 'A'"),
            ("d", 4, "RATED ASSEMBLY MATRIX & FINISH SCHEDULE"),  # slab fire ratings live here
            ("d", 5, "MISC. INTERIOR DETAILS - ROLL-IN SHOWER"),  # a slab recess may live here
            ("d", 6, "INTERIOR WALL SECTIONS")]
    assert set(rfi_review.sheets_out_of_scope(rows, ["interiors"])) == {("d", 1), ("d", 2)}
    assert rfi_review.sheets_out_of_scope(rows, ["rebar"]) == {}  # rebar names no sheets


def test_a_code_finding_touching_a_casework_sheet_is_left_out():
    from rfi_checks import Finding
    ev = lambda page: {"documentId": "d", "pageNumber": page}  # noqa: E731
    on_casework = Finding(check_type="missing_detail", fingerprint="a", confidence="medium", subject="1A/A5.1",
                          question="?", evidence=[ev(7), ev(1)], facts={})
    structural = Finding(check_type="missing_detail", fingerprint="b", confidence="medium", subject="24/S4.02",
                         question="?", evidence=[ev(3)], facts={})
    kept, left = rfi_review.without_out_of_scope_sheets([on_casework, structural], {("d", 1): "Interior"})
    assert kept == [structural] and left == 1
    assert rfi_review.without_out_of_scope_sheets([on_casework], {}) == ([on_casework], 0)


def test_the_ai_is_told_which_sheets_were_read_from_pictures():
    scope = {"pages": [{"sheetNumber": "S1.1A", "drawnText": True}, {"sheetNumber": "A1.5"}]}
    block = rfi_review.drawn_text_block(scope)
    assert "S1.1A" in block and "A1.5" not in block and "Never claim a symbol" in block
    assert rfi_review.drawn_text_block({"pages": [{"sheetNumber": "A1.5"}]}) == ""


def test_a_kept_placement_question_never_says_a_symbol_is_missing():
    """The Victaulic RFI 003 package said "No step symbol … could be found"; S1.1A draws it (note 13)."""
    steps = {"checkId": "CE-04-05-Q01", "kind": "missing", "element": "Wall footing steps",
             "location": "Foundation plans S1.1A, S1.1B, S1.1C",
             "issue": "No step symbol or grid dimension for any step location could be found on the foundation plans.",
             "why": ""}
    reject = {"decision": "reject", "basis": "answered_elsewhere", "reason": "Note 13 sends the step to detail 8/S3.1.",
              "question": "What step height does 8/S3.1 require?"}
    q = rfi_review.kept_for_placement(steps, reject)["question"]
    assert "symbol" not in q and "could be found" not in q
    assert q.startswith("Wall footing steps are not dimensioned from the grid lines. Please locate each one from the grids.")
    assert "S1.1A" in q


def _ev(sheet, kind="crop"):
    from types import SimpleNamespace
    return SimpleNamespace(sheet_number=sheet, kind=kind)


def test_a_symbol_absence_on_picture_read_sheets_becomes_the_grid_question():
    # Victaulic, the 26 Nov run: kept as "Footing step locations not shown", why "no step symbol visible",
    # asking also for top-of-footing elevations — which the boxed tags beside each step give.
    from rfi_review import absent_on_picture_sheets, placement_only
    candidate = {"element": "Wall footing steps", "evidenceIds": ["ev1", "ev2"], "location": "S1.1A, S1.1B",
                 "issue": "Footing step locations are not shown on the foundation plans.",
                 "why": "The plans show only boxed footing elevations along walls, with no step symbol visible."}
    decision = {"decision": "keep", "subject": "Footing step locations not shown on foundation plans",
                "question": "Where do footing steps occur, and what are the top-of-footing elevations each side?"}
    evidence = {"ev1": _ev("S1.1A"), "ev2": _ev("S1.1B")}
    assert absent_on_picture_sheets(candidate, decision, evidence, {"S1.1A", "S1.1B"})
    # A sheet with a text layer among them: the claim may be right, leave it.
    assert not absent_on_picture_sheets(candidate, decision, evidence, {"S1.1A"})
    kept = placement_only(candidate, decision)
    assert kept["question"].startswith("Wall footing steps are not dimensioned from the grid lines.")
    assert "elevation" not in kept["question"] and kept["confidence"] == "low"


def test_a_detail_nothing_points_to_is_asked_where_it_applies_not_for_grid_dimensions():
    """9502 bidder Q13, the 25 Dec paid run: C600 and C301 are read from pictures."""
    box = {"element": '6" box curb detail', "location": "C600", "why": "", "evidenceIds": ["ev1", "ev2"],
           "issue": 'C600 has a "6" BOX CURB" detail. No box curb callout is seen on the C301 site plan.'}
    asked = {"decision": "keep", "subject": 'Where does the 6" box curb detail on C600 apply?', "confidence": "medium", "why": "",
             "question": 'C600 includes a "6" BOX CURB" detail. Where does the 6" box curb detail apply?'}
    evidence = {"ev1": _ev("C600"), "ev2": _ev("C301")}
    assert rfi_review.absent_on_picture_sheets(box, asked, evidence, {"C600", "C301"}) and rfi_review._callout_claim(box)
    kept = rfi_review.applies_where(box, asked)
    assert (kept["question"], kept["confidence"]) == (asked["question"], "low") and "missed" in kept["why"]
    # A question that itself claims the callout is absent is reworded: the picture may hide one.
    claims = dict(asked, question="No box curb callout is shown on C301. Is it used?")
    assert rfi_review.applies_where(box, claims)["question"] == 'Where does the 6" box curb detail on C600 apply, or is it not used?'


def test_a_value_claim_is_not_a_symbol_absence():
    from rfi_review import absent_on_picture_sheets
    candidate = {"element": "Footing", "evidenceIds": ["ev1"], "issue": "The footing width is not dimensioned."}
    assert not absent_on_picture_sheets(candidate, {"decision": "keep"}, {"ev1": _ev("S1.1A")}, {"S1.1A"})


def test_a_title_the_sheet_prints_puts_it_out_of_scope_when_the_stored_title_is_a_drawing():
    # Victaulic A5.1: stored title "ELEV @ LOBBY 101", printed title "INTERIOR / ELEVATIONS & / DETAILS".
    from rfi_review import sheets_out_of_scope
    a51 = "ELEV @ LOBBY 101\nTMF FABRICATION FACILITY\nINTERIOR\nELEVATIONS &\nDETAILS\nA5.1"
    plan = "FLOOR PLAN - 1ST FLOOR\nREFER TO INTERIOR ELEVATIONS\nFOR CASEWORK SEE A5.1"
    index = "\\n".join(f"A{n}.1 SHEET {n}" for n in range(1, 7)) + "\nA5.1 INTERIOR ELEVATIONS & DETAILS"
    rows = [("d", 15, "ELEV @ LOBBY 101", a51), ("d", 6, "FLOOR PLAN - 1ST FLOOR", plan), ("d", 1, None, index)]
    assert set(sheets_out_of_scope(rows, ["interiors"])) == {("d", 15)}
    assert sheets_out_of_scope(rows, ["rebar"]) == {}


def test_an_absence_the_verifier_could_not_see_is_no_answer_and_is_kept_as_where():
    from rfi_review import _UNPROVEN_ABSENCE, overruled
    reason = ("The cited crops show no footing-step symbol that lacks a location, so a missing step dimension "
              "cannot be seen.")
    assert _UNPROVEN_ABSENCE.search(reason)
    problem = {"element": "Wall footing steps", "location": "S1.1A",
               "issue": "Footing step symbols are tied to detail 8/S3.1 by note 13. No dimension locating each "
                        "step from the grid lines is given, so the step positions cannot be set out."}
    kept = overruled(problem, {"decision": "reject"})
    assert kept["question"].endswith("Please locate each one from the grids. (S1.1A)")
    assert "provide it" not in kept["question"]


def test_the_diagnostics_export_starts(monkeypatch):
    # The 26 Nov paid run lost its export: "discovery_system() takes 0 positional arguments but 1 was given".
    import contextlib
    import rfi_review

    class Conn:
        def execute(self, *a, **k):
            return self

        def fetchall(self):
            return []

    class Rec:
        def __init__(self):
            self.files = {}

        def write_json(self, path, data):
            self.files[path] = data

        def __getattr__(self, name):
            return lambda *a, **k: None

    rec = Rec()
    monkeypatch.setattr(rfi_review.diagnostics, "enabled", lambda: True)
    monkeypatch.setattr(rfi_review.diagnostics, "start", lambda *a, **k: rec)
    monkeypatch.setattr(rfi_review.db, "connect", lambda: contextlib.nullcontext(Conn()))
    assert rfi_review._diag_start({"id": "r", "projectId": "p", "scope": {"pages": [], "chunks": []}}) is rec
    assert set(rec.files["run/settings.json"]["prompts"]) == {"discovery", "reasoning", "verification"}


def test_the_scan_reads_the_saved_scope_over_the_defaults(monkeypatch):
    class Conn:
        def __init__(self, row): self.row = row
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a): return self
        def fetchone(self): return self.row

    for row, want in (((["rebar"],), ["rebar"]), (([],), []), ((None,), ["rebar", "interiors"]), (None, ["rebar", "interiors"])):
        monkeypatch.setattr(rfi_review.db, "connect", lambda row=row: Conn(row))
        assert rfi_review.project_out_of_scope("p") == want

    def broken():
        raise RuntimeError("db down")
    monkeypatch.setattr(rfi_review.db, "connect", broken)
    assert rfi_review.project_out_of_scope("p") == ["rebar", "interiors"]


def test_words_on_a_sheet_that_are_not_its_title_do_not_put_it_out_of_scope():
    # Warner Park A400 (exterior elevations), A800 (enlarged plans), Denver A-541, 8027 A101, UT Law A1.01.
    from rfi_review import sheets_out_of_scope
    rows = [("d", 1, None, "EXTERIOR ELEVATIONS\nINTERIOR ELEVATION FOR GLAZING TYPES"),
            ("d", 2, None, "ENLARGED PLANS &\nINTERIOR ELEVATIONS"),
            ("d", 3, None, "SCHEDULED WALL FINISH, RE:\nINTERIOR ELEVATIONS"),
            ("d", 4, None, "35 BUILDING SIGNAGE\nCASEWORK LOCATIONS. EXTEND BLOCKING"),
            ("d", 5, "ARCHITECTURAL SITE PLAN", "SIGNAGE\nINTERIOR ELEVATIONS"),
            ("d", 6, None, "DKB JWH INTERIOR ELEVATIONS"),
            ("d", 7, None, "SIGNAGE SCHEDULE"),
            ("d", 8, None, "4:35:16 PM\nA-711 FINISH FLOOR PLAN -\nLEVEL 1"),  # Denver
            ("d", 9, None, "SIGN LOCATION ELEVATIONS & DETAILS"),
            ("d", 10, None, "FURNITURE AND EQUIPMENT\nSCHEDULE")]  # VA Tucson AE-602: 54 models TBD, bought by the owner
    assert set(sheets_out_of_scope(rows, ["interiors"])) == {("d", 6), ("d", 7), ("d", 8), ("d", 9), ("d", 10)}


def test_a_sheet_that_is_only_the_finish_legend_is_out_of_scope():
    from rfi_review import sheets_out_of_scope
    rows = [("d", 1, "FINISH LEGEND", ""), ("d", 2, "FINISH LEGEND CONT'D & FINISH SCHEDULE SECOND FLOOR", ""),
            ("d", 3, "FLOOR PLAN", "FINISH LEGEND"), ("d", 4, None, "FINISH LEGEND\nDOOR TYPES")]  # a heading on other work
    assert set(sheets_out_of_scope(rows, ["interiors"])) == {("d", 1)}
