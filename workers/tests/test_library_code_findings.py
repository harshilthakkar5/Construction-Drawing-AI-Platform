"""rfi_review.library_code_findings: a review keeps only the code findings
that stand on its own sheets — except a finding about the SET, which no
choice of one to four sheets can contain."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import rfi_checks  # noqa: E402
import rfi_review  # noqa: E402
import rfi_scan  # noqa: E402
from rfi_checks import Finding  # noqa: E402


def finding(check_type: str, page: int) -> Finding:
    ev = [{"documentId": "d", "pageNumber": page, "role": "finding", "bbox": None}]
    return Finding(check_type, f"{check_type}:{page}", "high", "s", "q", ev)


def test_a_missing_level_is_kept_whatever_sheets_the_review_read(monkeypatch):
    # The review read page 5; the index and the plans either side of the gap are elsewhere.
    monkeypatch.setattr(rfi_scan, "load", lambda project_id: ([], []))
    monkeypatch.setattr(rfi_scan, "pinpoint_evidence", lambda *a: None)
    monkeypatch.setattr(rfi_checks, "run_all", lambda pages, chunks, _, only: (
        [finding(t, 9) for t in sorted(only)] + [finding(t, 5) for t in sorted(only)], []))
    scope = {"pages": [{"documentId": "d", "pageNumber": 5}]}
    found, _ = rfi_review.library_code_findings("p", scope, {"missing_plan_level", "dangling_reference"}, None, {"dangling_reference"})
    assert sorted(f.fingerprint for f in found) == [
        "dangling_reference:5", "missing_plan_level:5", "missing_plan_level:9",
    ]


def test_sheet_checks_keep_only_in_scope_findings_on_reviewed_structural_sheets(monkeypatch):
    def page(number, discipline):
        return rfi_checks.Page(f"p{number}", "d", number, number, None, discipline=discipline)

    def tbd(number, subject):
        f = finding("open_item_note", number)
        return Finding(f.check_type, subject, f.confidence, subject, "q", f.evidence)

    monkeypatch.setattr(rfi_scan, "load", lambda project_id: (
        [page(5, "structural"), page(6, "electrical"), page(9, "structural")], []))
    monkeypatch.setattr(rfi_scan, "pinpoint_evidence", lambda *a: None)
    monkeypatch.setattr(rfi_checks, "run_all", lambda pages, chunks, _, only: (
        [tbd(5, "WHEEL LOAD = TBD"), tbd(5, '#5 DOWELS AT xx" o/c'), tbd(6, "PANEL TBD"), tbd(9, "NOT REVIEWED TBD")], []))
    pages = [{"documentId": "d", "pageNumber": n} for n in (5, 6)]
    found = lambda out: [f.subject for f in rfi_review.library_code_findings(
        "p", {"pages": pages, "outOfScope": out}, {"open_item_note"}, None)[0]]
    assert found(["rebar"]) == ["WHEEL LOAD = TBD"]
    assert found([]) == ["WHEEL LOAD = TBD", '#5 DOWELS AT xx" o/c']


def test_a_sheet_check_answers_no_question():
    linked = {t: [rfi_review.SHEET_CREDIT] for t in rfi_review.SHEET_CODE_CHECKS}
    assert set(linked) <= {*rfi_review.TEXT_CODE_CHECKS, *rfi_review.PDF_CODE_CHECKS}
    for t in linked:
        assert rfi_review.credited(finding(t, 5), linked, {"name": "Columns"}) == [rfi_review.SHEET_CREDIT]
    results = rfi_review.check_results(["C01"], ["C01"], {}, [], [], [], {rfi_review.SHEET_CREDIT: 1})
    assert results["C01"]["outcome"] != "candidate_found"


def test_an_elements_own_checks_run_whichever_questions_are_ticked():
    import json
    lib = json.loads((Path(__file__).resolve().parents[2] / "packages/shared/data/rfi-library.json").read_text())
    checks = next(e for e in lib["elements"] if e["id"] == "CE-04-08")["codeChecks"]
    assert set(checks) == {"existing_wall_new_footing", "wall_without_section", "wall_material_conflict", "footing_size_conflict",
                           "wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict", "section_extent_unclear"}
    assert set(checks) <= set(rfi_review.PDF_CODE_CHECKS)
    # An unticked check answers no question; one a ticked question links to keeps that question.
    scope = {"library": {"element": {"name": "Walls", "codeChecks": checks},
                         "questions": [{"id": "Q1", "text": "?", "codeChecks": ["footing_size_conflict"]}]}}
    linked = rfi_review.linked_checks(["Q1"], rfi_review.library_checks(scope), scope)
    assert linked["footing_size_conflict"] == ["Q1"]
    assert linked["wall_without_section"] == linked["open_item_note"] == [rfi_review.SHEET_CREDIT]
    # Every review looks for missing sheets; ticking U-07 keeps the finding under U-07.
    assert linked["dangling_reference"] == [rfi_review.SHEET_CREDIT]
    u07 = {"library": {"element": {"name": "Walls"}, "questions": [{"id": "U7", "text": "?", "codeChecks": ["dangling_reference"]}]}}
    assert rfi_review.linked_checks(["U7"], rfi_review.library_checks(u07), u07)["dangling_reference"] == ["U7"]
    # A review planned before elements had checks, and one that is not by element.
    assert "wall_without_section" not in rfi_review.linked_checks(["C01"], {}, {})


def test_a_missing_sheet_is_kept_off_structural_sheets_only_when_its_question_is_ticked(monkeypatch):
    page = lambda n, d: rfi_checks.Page(f"p{n}", "d", n, n, None, discipline=d)
    monkeypatch.setattr(rfi_scan, "load", lambda project_id: ([page(5, "structural"), page(6, "electrical")], []))
    monkeypatch.setattr(rfi_scan, "pinpoint_evidence", lambda *a: None)
    monkeypatch.setattr(rfi_checks, "run_all", lambda pages, chunks, _, only: (
        [finding("dangling_reference", 5), finding("dangling_reference", 6)], []))
    scope = {"pages": [{"documentId": "d", "pageNumber": n} for n in (5, 6)]}
    kept = lambda asked: [f.fingerprint for f in rfi_review.library_code_findings("p", scope, {"dangling_reference"}, None, asked)[0]]
    assert kept(()) == ["dangling_reference:5"]
    assert kept({"dangling_reference"}) == ["dangling_reference:5", "dangling_reference:6"]


def test_an_unmarked_column_answers_the_columns_question():
    import json
    lib = json.loads((Path(__file__).resolve().parents[2] / "packages/shared/data/rfi-library.json").read_text())
    q = next(q for q in lib["questions"] if q["id"] == "CE-07-01-Q01")
    assert "unmarked_element" in q["codeChecks"] and q["tier"] == "primary"
