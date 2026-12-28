"""The full targeted review (RFI-A): catalogue-driven discovery with an
inventory, gaps and not-applicable claims; discovery split into calls by the
run's input limit; per-question outcomes for all 16; the token ceiling; a
revoked user; needs-evidence searches; the measured aids (C03 offsets, G02
level index); and the historical-RFI filter.

Every model here is a stub. These tests say what the code does with ANY
reply — they say nothing about how well a real model reviews drawings, and
nothing in this file may be quoted as an accuracy figure.
"""

import ast
import inspect
import json
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest  # noqa: E402

import rfi_review  # noqa: E402
import review_aids  # noqa: E402
import rfi_sources  # noqa: E402
from plan_match import Element  # noqa: E402
from rfi_review import Evidence  # noqa: E402
from test_rfi_review import CLIENT_PDF, FakeModel, _candidates, _row, _seed, database, ev, needs_db  # noqa: E402,F401

ALL = list(rfi_review.CHECKS)


# --- discovery parsing -------------------------------------------------------------


def test_discovery_keeps_inventory_gaps_and_not_applicable_only_with_server_evidence():
    raw = json.dumps({
        "observations": [{"checkId": "C01", "statement": "C-6 at 3/C", "evidenceIds": ["ev1"]}],
        "inventory": [
            {"checkId": "C01", "entity": "column C-6", "location": "3/C", "fields": [
                {"name": "size", "value": "14 x 30", "state": "supported", "evidenceIds": ["ev1"]},
                {"name": "base elevation", "value": "invented", "state": "supported", "evidenceIds": ["ev999"]},
                {"name": "top", "state": "unknown"},
            ]},
            {"checkId": "X99", "entity": "nothing"},
        ],
        "gaps": [{"checkId": "C01", "field": "base elevation", "reason": "not shown"}, {"checkId": "C01", "field": ""}],
        "notApplicable": [
            {"checkId": "B01", "reason": "no beams on this slab plan", "evidenceIds": ["ev1"]},
            {"checkId": "B02", "reason": "trust me", "evidenceIds": []},
        ],
    })
    got = rfi_review.parse_discovery(raw, {"ev1"}, {"C01", "B01", "B02"})
    fields = {f["name"]: f for f in got["inventory"][0]["fields"]}
    assert fields["size"]["state"] == "supported" and fields["size"]["value"] == "14 x 30"
    # Claimed support with evidence the server never issued is not support.
    assert fields["base elevation"] == {"name": "base elevation", "value": None, "state": "unknown", "evidenceIds": [], "derived": False}
    assert len(got["inventory"]) == 1
    assert [g["field"] for g in got["gaps"]] == ["base elevation"]
    # "Does not apply" is a claim about the drawing: without evidence it is dropped.
    assert [n["checkId"] for n in got["notApplicable"]] == ["B01"]


def test_needs_evidence_without_anything_to_search_for_is_an_ordinary_rfi():
    raw = json.dumps({"candidates": [
        {"checkId": "C01", "kind": "missing", "disposition": "needs_evidence", "searchFor": "", "issue": "x", "evidenceIds": ["ev1"]},
        {"checkId": "C01", "kind": "missing", "disposition": "needs_evidence", "searchFor": "COLUMN SCHEDULE", "issue": "y", "evidenceIds": ["ev1"]},
    ]})
    got, _ = rfi_review.parse_candidates(raw, {"ev1"}, {"C01"})
    assert [c["disposition"] for c in got] == ["rfi", "needs_evidence"]
    assert got[1]["searched"] == []


# --- batching ----------------------------------------------------------------------


def _img(eid, page, doc="d"):
    e = ev(eid, "page", page=page, doc=doc)
    e.image = b"png"
    return e


def test_discovery_keeps_a_page_together_and_puts_pairs_first():
    items = [ev("ev1", page=1, text="a" * 400), _img("ev2", 1), ev("ev3", page=2, text="b" * 400), _img("ev4", 2)]
    pair = [_img("ev5", 1), _img("ev6", 2)]
    batches, unread = rfi_review.discovery_batches(items, pair, max_input=2500 + 5000, max_batches=5)
    assert [[e.id for e in b] for b in batches] == [["ev5", "ev6", "ev1"], ["ev2", "ev3", "ev4"]] or all(
        len({(e.document_id, e.page_number) for e in b if e.id not in ("ev5", "ev6")}) <= 2 for b in batches
    )
    assert batches[0][0].id == "ev5" and unread == []


def test_what_does_not_fit_the_call_cap_is_returned_unread_lowest_rank_last():
    items = [_img(f"ev{i}", page=i) for i in range(1, 7)]
    batches, unread = rfi_review.discovery_batches(items, [], max_input=2500 + 2 * rfi_review.IMAGE_TOKENS, max_batches=2)
    assert [e.id for b in batches for e in b] == ["ev1", "ev2", "ev3", "ev4"]
    assert [e.id for e in unread] == ["ev5", "ev6"]


def test_a_page_larger_than_one_call_is_split_not_dropped():
    items = [_img(f"ev{i}", page=1) for i in range(1, 5)]
    batches, unread = rfi_review.discovery_batches(items, [], max_input=2500 + rfi_review.IMAGE_TOKENS, max_batches=9)
    assert len(batches) == 4 and unread == []


# --- outcomes ----------------------------------------------------------------------


def _obs(cid):
    return {"checkId": cid, "statement": "seen", "evidenceIds": ["ev1"]}


def test_every_question_gets_an_outcome_and_none_is_a_silent_pass():
    selected = ["G01", "C01", "C02", "B01", "F01", "FL01"]
    got = rfi_review.check_results(
        ALL, selected, {"F04": {"reason": "not chosen"}},
        observations=[_obs("C01"), _obs("C02"), _obs("FL01")],
        gaps=[{"checkId": "F01", "field": "bottom elevation", "reason": "not shown"}],
        not_applicable=[{"checkId": "B01", "reason": "no beams here", "evidenceIds": ["ev1"]}],
        found={"C01": 2},
    )
    assert len(got) == 17
    assert got["C01"]["outcome"] == "candidate_found" and got["C01"]["candidates"] == 2
    assert got["C02"]["outcome"] == "complete_no_issue"
    assert got["B01"]["outcome"] == "not_applicable" and got["B01"]["reason"] == "no beams here"
    assert got["F01"]["outcome"] == "insufficient_evidence" and got["F01"]["gaps"] == ["bottom elevation: not shown"]
    assert got["G01"]["outcome"] == "insufficient_evidence"
    assert got["F04"] == {"outcome": "not_selected", "reason": "not chosen", "observations": 0, "candidates": 0, "gaps": []}


def test_a_problem_already_on_file_is_a_finding_not_a_clean_pass():
    got = rfi_review.check_results(
        ALL, ["G01", "C02"], {}, [_obs("G01"), _obs("C02")], [], [], {},
        known={"G01": ["“Grid names differ” is already RFI 002 in the RFI log"]},
    )
    assert got["G01"]["outcome"] == "candidate_found" and got["G01"]["candidates"] == 0
    assert "RFI 002" in got["G01"]["reason"]
    assert got["C02"]["outcome"] == "complete_no_issue"


def test_new_and_known_findings_are_both_reported():
    got = rfi_review.check_results(ALL, ["C01"], {}, [], [], [], {"C01": 1}, known={"C01": ["a", "b", "c", "d"]})
    reason = got["C01"]["reason"]
    assert reason.startswith("1 new candidate(s)") and "found again: c" in reason and "1 more" in reason


def test_already_found_names_the_place_to_act():
    assert rfi_review.already_found("accepted", "targeted_review", 2, "open") == "already RFI 002 in the RFI log"
    assert "(voided)" in rfi_review.already_found("accepted", "deterministic_scan", 7, "void")
    assert "Dismissed" in rfi_review.already_found("dismissed", "targeted_review", None, None)
    assert "Find RFIs in drawings" in rfi_review.already_found("pending", "deterministic_scan", None, None)


def test_unread_evidence_never_reports_no_issue():
    got = rfi_review.check_results(ALL, ["C02"], {}, [_obs("C02")], [], [], {}, omitted=True)
    assert got["C02"]["outcome"] == "insufficient_evidence" and "not read" in got["C02"]["reason"]


def test_a_budget_stop_fails_what_it_did_not_finish_but_keeps_what_it_found():
    got = rfi_review.check_results(ALL, ["G01", "C01"], {}, [_obs("C01")], [], [], {"G01": 1}, stopped="reached its token budget")
    assert got["G01"]["outcome"] == "candidate_found"
    assert got["C01"]["outcome"] == "failed" and "token budget" in got["C01"]["reason"]


# --- the rules on aids --------------------------------------------------------------


def _decision(**kw):
    return {"decision": "keep", "reason": "", "subject": "Column C-6", "question": "Is C-6 on grid 3?", "why": "", "priority": "normal", "confidence": "medium", **kw}


def test_an_aid_cannot_be_the_only_support_and_its_numbers_are_not_grounding():
    evidence = {"ev1": ev("ev1", "aid", text="MEASURED ... C-6 near 3/C: centre 5'-7\" right of grid line 3."), "ev2": ev("ev2", page=2, text="COLUMN C-6 AT 3/C")}
    alone = {"checkId": "C03", "kind": "ambiguity", "element": "C-6", "location": "3/C", "evidenceIds": ["ev1"]}
    assert "derived" in rfi_review.guard(alone, _decision(), evidence, [])
    both = dict(alone, evidenceIds=["ev1", "ev2"])
    assert rfi_review.guard(both, _decision(), evidence, []) is None
    # 5'-7" exists only in the aid: the question may not state it.
    assert "states 5" in rfi_review.guard(both, _decision(question="Is C-6 offset 5'-7\" from grid 3?"), evidence, [])


def test_a_grid_mark_reading_cannot_be_the_only_support():
    # UT Law S1.101: "Pier label between grids" was kept low on the reading alone.
    evidence = {"ev1": ev("ev1", "gridmarks", text="P-42 is printed between 2.3/B and 2.7/B, equally near both."),
                "ev2": ev("ev2", page=2, text="P-42 (-6' - 0\") G. LIME")}
    alone = {"checkId": "F04", "kind": "missing", "element": "P-42", "location": "2.3/B", "evidenceIds": ["ev1"]}
    assert "derived" in rfi_review.guard(alone, _decision(subject="Pier P-42", question="Where is P-42?"), evidence, [])
    assert rfi_review.guard(dict(alone, evidenceIds=["ev1", "ev2"]), _decision(subject="Pier P-42", question="Where is P-42?"), evidence, []) is None


def test_thinking_is_a_budget_only_when_the_plan_set_one():
    assert rfi_review.thinking_setting({"limits": {"maxThinkingTokens": 4096, "thinkingEffort": "low"}}) == "budget:4096"
    assert rfi_review.thinking_setting({"limits": {"maxThinkingTokens": None, "thinkingEffort": "high"}}) == "high"
    assert rfi_review.thinking_setting({"thinkingRequested": "low"}) == "low"


def test_the_transport_maps_a_budget_to_what_each_model_takes():
    import llm

    assert llm._claude_stage_thinking("claude-haiku-4-5", "budget:3000") == ({"type": "enabled", "budget_tokens": 3000}, None, 3000)
    assert llm._claude_stage_thinking("claude-sonnet-5", "budget:3000")[1] == {"effort": "medium"}
    assert llm._stage_thinking_intended("gemini-2.5-flash", "budget:3000") == {"thinking_budget": 3000}
    assert llm._stage_thinking_intended("gemini-3.6-flash", "budget:9000") == {"thinking_level": "high"}
    assert llm.thinking_budget("budget:10") == 1024 and llm.thinking_budget("low") is None


def test_usage_rows_are_tagged_with_the_run_that_paid_for_them():
    import usage

    assert usage.current_tag() is None
    with usage.tagged("run-1", "discovery", 2):
        assert usage.current_tag() == {"reviewRunId": "run-1", "stage": "discovery", "attempt": 2}
    assert usage.current_tag() is None


# --- C03: column offsets from the grid (four scenarios) -------------------------------

PTFT = 18.0  # 1/4" = 1'-0"
GRID = ({"3": 100.0, "4": 400.0}, {"C": 100.0, "D": 400.0})


def _col(cx, cy, w=36.0, h=18.0):
    return Element(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def test_c03_a_column_on_its_crossing_is_on_both_lines():
    offsets = review_aids.column_grid_offsets(*GRID, [_col(100.0, 400.0)], PTFT)
    text = review_aids.describe_offsets("S2.105", offsets, PTFT)
    assert offsets[0].crossing == "3/D"
    assert "centre on grid line 3, on grid line D" in text
    assert "(2'-0\" x 1'-0\")" in text


def test_c03_an_offset_column_is_measured_at_the_printed_scale_with_its_direction():
    offsets = review_aids.column_grid_offsets(*GRID, [_col(100.0 + 21.0, 100.0 - 9.0)], PTFT)
    text = review_aids.describe_offsets("S2.105", offsets, PTFT)
    # 21pt at 18pt/ft is 1'-2"; 9pt is 0'-6".
    assert "1'-2\" right of grid line 3" in text and "0'-6\" above grid line C" in text
    assert text.startswith("MEASURED on S2.105 from the PDF geometry, not printed on the drawing")


def test_c03_with_no_grid_measures_nothing():
    assert review_aids.column_grid_offsets({}, {}, [_col(100.0, 100.0)], PTFT) == []
    assert review_aids.column_grid_offsets({"3": 100.0}, {}, [_col(100.0, 100.0)], PTFT) == []


def test_c03_with_no_scale_reports_points_and_says_they_cannot_be_compared():
    offsets = review_aids.column_grid_offsets(*GRID, [_col(110.0, 100.0)], None)
    text = review_aids.describe_offsets("S2.105", offsets, None)
    assert "10 pt right of grid line 3" in text and "cannot be compared with printed dimensions" in text


def test_c03_a_column_far_from_every_crossing_belongs_to_none():
    assert review_aids.column_grid_offsets(*GRID, [_col(250.0, 250.0)], PTFT) == []


# --- G02: the level index ---------------------------------------------------------


def test_g02_lists_levels_and_elevations_with_their_sheets():
    text = review_aids.level_index([
        ("S2.105", "LEVEL 5 FORMING PLAN  T.O.S. EL. 48'-0\""),
        ("A3.01", "LEVEL 5 ENLARGED PLAN  LEVEL 6 ABOVE"),
    ])
    assert "LEVEL 5: S2.105, A3.01" in text and "LEVEL 6: A3.01" in text
    assert "48'-0\"" in text and "not a finding" in text
    assert review_aids.level_index([("S1", "GENERAL NOTES")]) is None


# --- historical RFIs are never input ---------------------------------------------------


def test_an_rfi_form_reads_as_one_and_a_drawing_note_does_not():
    form = "BIM RFI:\n Date Issued:\n Author:\n Plan/Sheet:\n Discrepancies in dimensions and column location."
    assert rfi_sources.looks_like_rfi_text(form)
    assert rfi_sources.looks_like_rfi_text("REQUEST FOR INFORMATION  RFI NO. 12  QUESTION: ...  RESPONSE: ...")
    assert not rfi_sources.looks_like_rfi_text("GENERAL NOTES: SUBMIT AN RFI FOR ANY DISCREPANCY. REQUEST FOR INFORMATION SHALL ...")
    assert not rfi_sources.looks_like_rfi_text("LEVEL 5 FORMING PLAN  COLUMN C-6")


def test_the_filename_rule_is_the_apis():
    ts = (Path(__file__).resolve().parents[2] / "apps/api/src/rfiSources.ts").read_text()
    assert "rfi_sources.py" in ts


# --- against a real database ---------------------------------------------------------


@needs_db
def test_a_person_removed_from_the_project_stops_the_run_before_any_call(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    with database.connect() as conn:
        other = str(uuid.uuid4())
        conn.execute("INSERT INTO users (id, email, name, \"passwordHash\") VALUES (%s, %s, 'other', 'x')", (other, f"{other}@test.invalid"))
        conn.execute('UPDATE projects SET "ownerId" = %s WHERE id = %s', (other, seeded["project"]))
    model = FakeModel()
    monkeypatch.setattr(llm, "complete", model)
    assert rfi_review.run(seeded["run"])["reason"] == "access revoked"
    assert model.calls == []
    status, _, error, *_ = _row(database, seeded["run"])
    assert status == "cancelled" and "no longer has access" in error


@needs_db
def test_a_member_keeps_access(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    with database.connect() as conn:
        other = str(uuid.uuid4())
        conn.execute("INSERT INTO users (id, email, name, \"passwordHash\") VALUES (%s, %s, 'other', 'x')", (other, f"{other}@test.invalid"))
        conn.execute('UPDATE projects SET "ownerId" = %s WHERE id = %s', (other, seeded["project"]))
        conn.execute('INSERT INTO project_members ("projectId", "userId") VALUES (%s, %s)', (seeded["project"], seeded["user"]))
    monkeypatch.setattr(llm, "complete", FakeModel())
    assert rfi_review.run(seeded["run"]).get("kept") == 1


@needs_db
def test_the_token_ceiling_stops_before_a_call_and_the_run_is_partial(database, monkeypatch):
    import llm

    # The stub bills 150 tokens a call: discovery and reasoning fit under 200,
    # verification would not be sent.
    seeded = _seed(database, checks=("G01", "C01"), limits={"maxTotalTokens": 200})
    model = FakeModel()
    monkeypatch.setattr(llm, "complete", model)
    result = rfi_review.run(seeded["run"])
    assert [c["stage"] for c in model.calls] == ["discovery", "reasoning"]
    assert result["partial"] is True and result["kept"] == 0
    with database.connect() as conn:
        status, results, coverage = conn.execute(
            'SELECT status::text, "checkResults", coverage FROM rfi_review_runs WHERE id = %s', (seeded["run"],)
        ).fetchone()
    assert status == "partial"
    assert results["C01"]["outcome"] == "failed" and "token budget" in results["C01"]["reason"]
    # What the exact grid comparison found before the stop is kept.
    assert results["G01"]["outcome"] == "candidate_found"
    assert any("300" in o or "budget" in o for o in coverage["omissions"])
    assert {r[0] for r in _candidates(database, seeded["project"])} == {"grid_mismatch"}


@needs_db
def test_a_small_input_limit_splits_discovery_and_says_what_it_did_not_read(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",), limits={"maxInputTokens": 2500 + 2 * rfi_review.IMAGE_TOKENS + 400, "maxBatches": 1})
    calls = []

    def quiet(system, user, **kw):
        calls.append(("DISCOVERY" in system, len(kw.get("images") or [])))
        return llm.Reply(text=json.dumps({"observations": []}), stop_reason="end_turn", model="stub", input_tokens=10, output_tokens=5)

    monkeypatch.setattr(llm, "complete", quiet)
    result = rfi_review.run(seeded["run"])
    assert result["batches"] == 1 and result["unread"] > 0 and result["partial"] is True
    # Nothing observed: reasoning and verification are not paid for.
    assert calls == [(True, calls[0][1])]
    with database.connect() as conn:
        status, results, coverage, manifest = conn.execute(
            'SELECT status::text, "checkResults", coverage, "evidenceManifest" FROM rfi_review_runs WHERE id = %s', (seeded["run"],)
        ).fetchone()
    assert status == "partial" and "were not read" in coverage["omissions"][0]
    assert results["C01"]["outcome"] == "insufficient_evidence"
    assert any(m["batch"] is None for m in manifest) and any(m["batch"] == 1 for m in manifest)


@needs_db
def test_needs_evidence_searches_the_project_and_shows_verification_what_it_found(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    # A schedule elsewhere in the project, NOT in the planned scope.
    with database.connect() as conn:
        doc, page, chunk = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        conn.execute(
            'INSERT INTO documents (id, "projectId", filename, "spacesKey", pages, status) VALUES (%s, %s, \'s6.pdf\', \'k\', 1, \'completed\')',
            (doc, seeded["project"]),
        )
        conn.execute(
            'INSERT INTO pages (id, "documentId", "pageNumber", "combinedPageNumber", "sheetNumber") VALUES (%s, %s, 1, 3, \'S6.01\')',
            (page, doc),
        )
        conn.execute(
            'INSERT INTO chunks (id, "pageId", text, bbox, "tokenCount", kind) VALUES (%s, %s, %s, %s, 10, \'text\')',
            (chunk, page, "COLUMN SCHEDULE: MARK C-6 SIZE 14 X 30 CONCRETE", json.dumps({"x": 1, "y": 1, "width": 9, "height": 9})),
        )
        conn.execute('INSERT INTO chunk_identifiers ("chunkId", identifier) SELECT %s, unnest(cdip_identifiers(%s))', (chunk, "COLUMN SCHEDULE: MARK C-6"))

    model = FakeModel()
    original = model.__call__

    def with_search(system, user, **kw):
        reply = original(system, user, **kw)
        if "REASONING" in system:
            body = json.loads(reply.text)
            body["candidates"][0].update(disposition="needs_evidence", searchFor="column schedule C-6")
            return llm.Reply(text=json.dumps(body), stop_reason="end_turn", model="stub", input_tokens=100, output_tokens=50)
        return reply

    monkeypatch.setattr(llm, "complete", with_search)
    rfi_review.run(seeded["run"])
    verification = [c for c in model.calls if c["stage"] == "verification"][0]["user"]
    assert "column schedule: mark c-6" in verification.lower() and '"searched": ["ev' in verification
    with database.connect() as conn:
        coverage = conn.execute("SELECT coverage FROM rfi_review_runs WHERE id = %s", (seeded["run"],)).fetchone()[0]
    assert {"query": "C01: column schedule C-6", "found": 1, "stage": "verification"} in coverage["searchLog"]
    saved = [r for r in _candidates(database, seeded["project"]) if r[0] == "C01"][0]
    assert any(e.get("role") == "context" and e["sheetNumber"] == "S6.01" for e in saved[6])


@needs_db
def test_an_excluded_document_is_never_found_by_a_search(database):
    project = str(uuid.uuid4())
    with database.connect() as conn:
        conn.execute("INSERT INTO projects (id, name) VALUES (%s, 'excluded search')", (project,))
        for included in (True, False):
            doc, page, chunk = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
            conn.execute(
                'INSERT INTO documents (id, "projectId", filename, "spacesKey", pages, status, "includeInRfiAnalysis") '
                "VALUES (%s, %s, 'x.pdf', 'k', 1, 'completed', %s)",
                (doc, project, included),
            )
            conn.execute('INSERT INTO pages (id, "documentId", "pageNumber", "combinedPageNumber") VALUES (%s, %s, 1, 1)', (page, doc))
            conn.execute(
                'INSERT INTO chunks (id, "pageId", text, bbox, "tokenCount", kind) VALUES (%s, %s, %s, \'{}\', 5, \'text\')',
                (chunk, page, f"PILE CAP SCHEDULE {'LIVE' if included else 'OLD RFI'}"),
            )
    hits = rfi_review.resolving_search(project, "pile cap schedule", set())
    assert [h["text"] for h in hits] == ["PILE CAP SCHEDULE LIVE"]


@needs_db
def test_an_rfi_form_is_excluded_at_ingest_unless_a_person_decided(database):
    project = str(uuid.uuid4())
    with database.connect() as conn:
        conn.execute("INSERT INTO projects (id, name) VALUES (%s, 'ingest exclusion')", (project,))
        docs = {}
        for name, reason in (("fresh", None), ("decided", "Included in RFI review by a person")):
            doc = str(uuid.uuid4())
            docs[name] = doc
            conn.execute(
                'INSERT INTO documents (id, "projectId", filename, "spacesKey", pages, status, "rfiExclusionReason") '
                "VALUES (%s, %s, 'scan_0042.pdf', 'k', 1, 'completed', %s)",
                (doc, project, reason),
            )
            conn.execute(
                'INSERT INTO pages (id, "documentId", "pageNumber", "combinedPageNumber", text) VALUES (%s, %s, 1, 1, %s)',
                (str(uuid.uuid4()), doc, "BIM RFI: Date Issued: Author: Plan/Sheet: A3.27"),
            )
        assert rfi_sources.exclude_if_rfi(conn, docs["fresh"]) is True
        assert rfi_sources.exclude_if_rfi(conn, docs["decided"]) is False
        rows = dict(conn.execute('SELECT id, "includeInRfiAnalysis" FROM documents WHERE "projectId" = %s', (project,)).fetchall())
    assert rows == {docs["fresh"]: False, docs["decided"]: True}


@needs_db
def test_c03_hands_discovery_the_measured_offsets_as_an_aid(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C03", "G02"))
    seen = []

    def quiet(system, user, **kw):
        seen.append(user)
        return llm.Reply(text=json.dumps({"observations": []}), stop_reason="end_turn", model="stub", input_tokens=10, output_tokens=5)

    monkeypatch.setattr(llm, "complete", quiet)
    rfi_review.run(seeded["run"])
    assert 'kind="aid"' in seen[0]
    assert "MEASURED on A3.01 from the PDF geometry" in seen[0]
    with database.connect() as conn:
        notes = conn.execute("SELECT notes FROM rfi_review_runs WHERE id = %s", (seeded["run"],)).fetchone()[0]
    assert any(n.startswith("C03 aid:") for n in notes)


# --- "another drawing gives it" must be shown, not assumed ---------------------------


def test_a_rejection_saying_elsewhere_without_evidence_is_contested():
    shown = {"ev1", "ev2"}
    # RFI 006's actual rejection, in free text with no basis given.
    free = {"decision": "reject", "basis": "other", "answeredBy": [],
            "reason": "Slab penetration dimensions and offsets belong to forming plans (such as S2.102)."}
    assert rfi_review.contested(free, shown)
    assert rfi_review.contested({"decision": "reject", "basis": "answered_elsewhere", "answeredBy": []}, shown)
    # Pointing at evidence that was shown: the rejection stands.
    assert not rfi_review.contested({"decision": "reject", "basis": "answered_elsewhere", "answeredBy": ["ev2"]}, shown)
    # ...or naming it in the reason, as models often do.
    assert not rfi_review.contested({"decision": "reject", "basis": "answered_elsewhere",
                                     "reason": "S1.110 (ev2) gives the cap sizes"}, shown)
    assert rfi_review.contested({"decision": "reject", "basis": "answered_elsewhere",
                                 "reason": "S1.110 (ev9) gives the cap sizes"}, shown)  # never shown
    # Not visible / a different condition is not a claim about another drawing.
    assert not rfi_review.contested({"decision": "reject", "basis": "not_visible", "reason": "not shown on S0.302"}, shown)
    assert not rfi_review.contested({"decision": "reject", "basis": "other", "reason": "the opening is not shown on S0.302"}, shown)
    assert not rfi_review.contested({"decision": "keep"}, shown)
    # The specifications or a standard govern: right for a drawing set, never overruled (Leland).
    assert not rfi_review.contested({"decision": "reject", "basis": "other", "answeredBy": [],
                                     "reason": "Time intervals between adjacent pours are governed by project concrete "
                                               "specifications and ACI standards rather than annotated on plan sheets."}, shown)
    assert not rfi_review.contested({"decision": "reject", "basis": "answered_elsewhere", "reason": "see Division 03 specs"}, shown)


def test_a_rejection_resting_on_a_reference_callout_is_contested():
    """Leland RFI 009 was set aside twice for "references plan sheets ('T.O.C. SEE
    PLAN')" and "refers T.O.C. to plan … directs weir geometry to Civil" — a callout
    is not the value it points to, so it must be shown before the rejection stands."""
    shown = {"ev1", "ev2"}
    for reason in (
        "Detail 10/S4.10 intentionally references plan sheets ('T.O.C. SEE PLAN') and civil drawings.",
        "It refers T.O.C. to plan and 24/S4.02, and directs weir geometry to Civil drawings per note.",
        "The detail defers the pier centre to the plan.",
        "T.O.C. SEE 24/S4.02.",
    ):
        for basis in ("other", "different_condition"):
            assert rfi_review.contested({"decision": "reject", "basis": basis, "reason": reason, "answeredBy": []}, shown), reason
        # Citing the evidence that PRINTS the value lets it stand; so does "not visible".
        assert not rfi_review.contested({"decision": "reject", "basis": "other", "reason": reason, "answeredBy": ["ev2"]}, shown)
        assert not rfi_review.contested({"decision": "reject", "basis": "not_visible", "reason": reason}, shown)
    assert not rfi_review.contested({"decision": "reject", "basis": "different_condition",
                                     "reason": "The two sources show different walls at different levels."}, shown)
    assert not rfi_review.contested({"decision": "reject", "basis": "other",
                                     "reason": "Mix strength is governed by the specifications; see ACI 301."}, shown)


# Leland RFI 009 as a real Claude run proposed it (2 Nov): three claims in one problem, the real
# one being "T.O.C. is 'SEE PLAN' but the plan gives only slab elevations".
_BUNDLED = {
    "checkId": "CE-04-12-Q01", "kind": "missing", "location": "S4.10 details 8 and 13",
    "element": "Basement retaining walls, details 8 and 13 on S4.10",
    "issue": "Wall height, heel and toe dimensions are not printed. T.O.C. is 'SEE PLAN' but the plan gives only "
             "slab elevations. Detail 13 gives no wall thickness.",
    "why": "The T.O.C. reference to the plan is not answered by the plan.",
    "evidenceIds": ["ev51", "ev50", "ev1", "ev2"],
}
_RECHECK_REJECTION = {
    "decision": "reject", "basis": "other", "answeredBy": [], "confidence": "low",
    "subject": "Basement retaining wall dimensions on S4.10 details 8 and 13",
    "question": "Are the wall height and footing dimensions at details 8 and 13 given?",
    "reason": "The problem as written is not supported by the cited evidence. Detail 8 (ev51) prints the 10\" wall "
              "thickness, the 2'-0\" and 8\" vertical dimensions, and the grade beam reinforcement reference. Detail 13 "
              "(ev50) is a CMU wall on a retaining wall and drilled pier by the specialty retension subcontractor.",
}


def test_pointing_back_at_the_details_that_defer_a_value_does_not_settle_it():
    shown = {"ev1", "ev2", "ev50", "ev51", "ev55"}
    assert rfi_review.contested(_RECHECK_REJECTION, shown, _BUNDLED)
    # Citing OTHER evidence — the plan, say — still lets the rejection stand.
    assert not rfi_review.contested(dict(_RECHECK_REJECTION, answeredBy=["ev55"]), shown, _BUNDLED)
    # A problem that is not about a deferred value keeps the old rule: its own evidence cited stands.
    plain = dict(_BUNDLED, issue="Wall height, heel and toe dimensions are not printed.", why="")
    assert not rfi_review.contested(_RECHECK_REJECTION, shown, plain)


def test_an_overruled_deferral_asks_only_about_the_deferred_value():
    kept = rfi_review.overruled(_BUNDLED, _RECHECK_REJECTION)
    assert kept["question"] == ("T.O.C. is 'SEE PLAN' but the plan gives only slab elevations. Please give the value for "
                                "the basement retaining walls, details 8 and 13 on S4.10, or confirm which drawing shows it.")
    assert "heel" not in kept["question"] + kept["subject"] and "thickness" not in kept["question"] + kept["subject"]
    assert kept["subject"].startswith("Basement retaining walls, details 8 and 13 on S4.10: T.O.C. is 'SEE PLAN'")
    assert kept["confidence"] == "low" and kept["decision"] == "keep"
    assert rfi_review.deferral_claim("No sizes are given. Openings SEE ARCH. Depth unknown.") == "Openings SEE ARCH."
    assert rfi_review.deferral_claim("Shaft openings have no sizes.") == ""


def test_the_prompts_say_a_reference_is_not_a_value():
    assert "A reference is not a value" in rfi_review.reasoning_system(["F04"])
    assert "is not the value it points to" in rfi_review.verification_system()


def test_an_overruled_rejection_is_kept_at_low_and_says_why():
    candidate = {"element": "Level 2 slab openings", "issue": "Shaft openings have no sizes or grid dimensions.", "why": "plans show no sizes"}
    kept = rfi_review.overruled(candidate, {"decision": "reject", "confidence": "high", "subject": "", "question": ""})
    assert kept["decision"] == "keep" and kept["confidence"] == "low" and kept["priority"] == "normal"
    assert kept["subject"] == "Level 2 slab openings"
    assert kept["question"].startswith("Shaft openings have no sizes or grid dimensions. Please provide the missing "
                                      "information for the level 2 slab openings, or confirm")
    assert kept["why"].startswith("plans show no sizes") and "could not point to evidence" in kept["why"]


def test_decisions_carry_the_basis_and_what_to_look_for():
    raw = json.dumps({"decisions": [{"index": 0, "decision": "reject", "basis": "answered_elsewhere",
                                     "answeredBy": ["ev3", 7], "lookFor": "S2.102 slab openings"},
                                    {"index": 1, "decision": "reject", "basis": "nonsense"}]})
    parsed = rfi_review.parse_decisions(raw, 2)
    assert parsed[0]["basis"] == "answered_elsewhere" and parsed[0]["answeredBy"] == ["ev3"]
    assert parsed[0]["lookFor"] == "S2.102 slab openings"
    assert parsed[1]["basis"] == "other" and parsed[1]["answeredBy"] == []


def _elsewhere_model(second_reject_cites_search: bool):
    """Verification rejects problem 0 as "on another drawing" with nothing
    cited; the re-check either still cannot show it, or cites what the
    project search found."""
    import llm

    model = FakeModel()
    original = model.__call__
    model.verification_users = []

    def answer(system, user, **kw):
        reply = original(system, user, **kw)
        if "REASONING" in system or "DISCOVERY" in system:
            return reply
        model.verification_users.append(user)
        if "<recheck>" not in user:
            body = json.loads(reply.text)
            body["decisions"][0] = {"index": 0, "decision": "reject", "basis": "answered_elsewhere",
                                    "answeredBy": [], "lookFor": "column schedule C-6",
                                    "reason": "the size is given on the column schedule"}
            return llm.Reply(text=json.dumps(body), stop_reason="end_turn", model="stub", input_tokens=100, output_tokens=50)
        searched = re.findall(r'"searched": \["(ev\d+)"', user)
        decision = {"index": 0, "decision": "reject", "basis": "answered_elsewhere",
                    "answeredBy": searched[:1] if second_reject_cites_search else [],
                    "reason": "the schedule gives it", "confidence": "high", "subject": "Column C-6 on S2.105 but not A3.01",
                    "question": model.keep_question}
        return llm.Reply(text=json.dumps({"decisions": [decision]}), stop_reason="end_turn", model="stub",
                         input_tokens=100, output_tokens=50)

    return model, answer


def _schedule_elsewhere(database, project):
    with database.connect() as conn:
        doc, page, chunk = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        conn.execute('INSERT INTO documents (id, "projectId", filename, "spacesKey", pages, status) '
                     "VALUES (%s, %s, 's6.pdf', 'k', 1, 'completed')", (doc, project))
        conn.execute('INSERT INTO pages (id, "documentId", "pageNumber", "combinedPageNumber", "sheetNumber") '
                     "VALUES (%s, %s, 1, 3, 'S6.01')", (page, doc))
        conn.execute('INSERT INTO chunks (id, "pageId", text, bbox, "tokenCount", kind) VALUES (%s, %s, %s, %s, 10, \'text\')',
                     (chunk, page, "COLUMN SCHEDULE: MARK C-6 SIZE 14 X 30 CONCRETE", json.dumps({"x": 1, "y": 1, "width": 9, "height": 9})))
        conn.execute('INSERT INTO chunk_identifiers ("chunkId", identifier) SELECT %s, unnest(cdip_identifiers(%s))', (chunk, "COLUMN SCHEDULE: MARK C-6"))


@needs_db
def test_an_unproven_elsewhere_rejection_is_searched_rechecked_and_kept(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    _schedule_elsewhere(database, seeded["project"])
    model, answer = _elsewhere_model(second_reject_cites_search=False)
    monkeypatch.setattr(llm, "complete", answer)
    rfi_review.run(seeded["run"])
    assert len(model.verification_users) == 2
    with database.connect() as conn:
        confidence = conn.execute("SELECT confidence::text FROM rfi_candidates WHERE \"projectId\" = %s AND \"checkType\" = 'C01'",
                                  (seeded["project"],)).fetchone()[0]
    assert confidence == "low"  # the stub said high; a keep the code overruled a rejection for is saved Low
    recheck = model.verification_users[1]
    assert "<recheck>" in recheck and "column schedule: mark c-6" in recheck.lower()
    saved = [r for r in _candidates(database, seeded["project"]) if r[0] == "C01"]
    assert len(saved) == 1
    _, _, _, *_rest = _row(database, seeded["run"])
    notes = _row(database, seeded["run"])[4]
    assert any(n.startswith("Kept C01 column C-6: verification said another drawing gives it") for n in notes)


@needs_db
def test_an_elsewhere_rejection_that_cites_what_the_search_found_stands(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    _schedule_elsewhere(database, seeded["project"])
    model, answer = _elsewhere_model(second_reject_cites_search=True)
    monkeypatch.setattr(llm, "complete", answer)
    rfi_review.run(seeded["run"])
    assert len(model.verification_users) == 2
    assert [r for r in _candidates(database, seeded["project"]) if r[0] == "C01"] == []
    notes = _row(database, seeded["run"])[4]
    assert any("(re-checked)" in n for n in notes)
    # The person still sees it, with the reason, ready for "Keep as RFI".
    with database.connect() as conn:
        results = conn.execute('SELECT "checkResults" FROM rfi_review_runs WHERE id = %s', (seeded["run"],)).fetchone()[0]
    [entry] = [a for a in results["C01"]["setAside"] if a["reason"] == "the schedule gives it (re-checked)"]
    assert entry["checkType"] == "C01" and entry["fingerprint"] and entry["evidence"]


@needs_db
def test_a_not_visible_rejection_costs_no_second_call(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    model = FakeModel()
    original = model.__call__
    seen = []

    def answer(system, user, **kw):
        reply = original(system, user, **kw)
        if "VERIFICATION" in system:
            seen.append(user)
            return llm.Reply(text=json.dumps({"decisions": [
                {"index": 0, "decision": "reject", "basis": "not_visible", "reason": "no column is shown on S2.105"},
                {"index": 1, "decision": "reject", "basis": "different_condition", "reason": "other level"}]}),
                stop_reason="end_turn", model="stub", input_tokens=100, output_tokens=50)
        return reply

    monkeypatch.setattr(llm, "complete", answer)
    rfi_review.run(seeded["run"])
    assert len(seen) == 1


def test_a_named_sheet_is_found_in_any_numbering_style_and_only_if_the_project_has_it():
    sheets = {"A507": "A5.07", "S501": "S-501", "FP101": "FP101", "M21": "M 2.1"}
    reason = ("Sill heights are on stair section A5.07 and the S 501 details (see FP-101, M2.1); "
              "the window schedule A1.25 and grid C-30 are not in this project.")
    assert rfi_review.named_sheets(reason, sheets) == ["A5.07", "S-501", "FP101", "M 2.1"]
    assert rfi_review.named_sheets("shown on building elevations", sheets) == []
    assert rfi_review.named_sheets("", sheets) == []


@needs_db
def test_the_recheck_loads_the_sheet_a_rejection_names(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    _schedule_elsewhere(database, seeded["project"])
    model, answer = _elsewhere_model(second_reject_cites_search=True)
    original = answer

    def naming_s601(system, user, **kw):
        reply = original(system, user, **kw)
        if "VERIFICATION" in system and "<recheck>" not in user:
            body = json.loads(reply.text)
            body["decisions"][0].update(lookFor="", reason="the size is on schedule sheet S-6.01")
            return llm.Reply(text=json.dumps(body), stop_reason="end_turn", model="stub", input_tokens=100, output_tokens=50)
        return reply

    monkeypatch.setattr(llm, "complete", naming_s601)
    rfi_review.run(seeded["run"])
    recheck = model.verification_users[1]
    assert "column schedule: mark c-6" in recheck.lower()  # S6.01's own text, loaded by name (words sent in lower case)
    with database.connect() as conn:
        log_ = conn.execute("SELECT coverage FROM rfi_review_runs WHERE id = %s", (seeded["run"],)).fetchone()[0]["searchLog"]
    assert any(q["query"] == "C01 recheck: sheet S6.01" and q["found"] == 1 for q in log_)


# --- "By others" settles who designs an element, not its size or place (Leland RFI 008) ---

_WALL = {"issue": "The cantilevered retaining wall thickness and the drilled pier size and location at grid XA are not dimensioned on S2.31-A.",
         "element": "retaining wall at the cistern", "why": "Cannot be modelled."}


def test_a_by_others_rejection_of_a_geometry_question_is_kept_low():
    reject = {"decision": "reject", "basis": "other",
              "reason": "Detail 13/S4.10 marks the wall and piers 'BY OTHERS' / 'BY SPECIALTY RETENSION SYSTEM SUBCONTRACTOR'."}
    assert rfi_review.delegated(reject, _WALL)
    kept = rfi_review.kept_for_coordination(_WALL, reject)
    assert kept["decision"] == "keep" and kept["confidence"] == "low"
    assert "another party" in kept["question"] and "submittal" in kept["question"]
    assert rfi_review.delegated(dict(reject, reason="S4.10 detail 13 assigns both to the specialty retention subcontractor."), _WALL)
    assert not re.search(r"\d", kept["question"].replace("13/S4.10", "").replace("2.31", "").replace("XA", ""))


def test_by_others_does_not_overrule_other_rejections():
    assert not rfi_review.delegated({"decision": "reject", "reason": "Detail 11/S4.10 gives the wall as 10 inches."}, _WALL)
    assert not rfi_review.delegated({"decision": "keep", "reason": "by others"}, _WALL)
    # A field-verification duty stays the contractor's.
    assert not rfi_review.delegated({"decision": "reject", "reason": "Dimensions to be verified in field by contractor."}, _WALL)
    # Not about the element's geometry: who supplies it is the whole answer.
    assert not rfi_review.delegated({"decision": "reject", "reason": "Waterproofing is by others."},
                                    {"issue": "Waterproofing product is not named.", "element": "waterproofing"})


def test_a_kept_by_others_geometry_problem_is_low_and_never_asks_who():
    # The paid Retaining walls run: verification KEPT this one, at medium, asking "who provides it".
    wall = {"issue": "The cantilever retaining wall is noted '~20\" THICK' and 'BY OTHERS' with no stem, heel, toe, "
                     "reinforcement or elevation information.", "element": "Site retaining wall",
            "location": "S2.32-A and S2.31-A", "why": "Approximate thickness."}
    keep = {"decision": "keep", "question": "What is the firm wall thickness, and who provides it?", "confidence": "medium"}
    assert rfi_review.by_others_kept(keep, wall)
    kept = rfi_review.kept_for_coordination(wall, keep)
    assert kept["confidence"] == "low" and "who provides" not in kept["question"]
    assert kept["question"].endswith("(S2.32-A and S2.31-A)") and "set it aside" not in kept["why"]
    # A rejection, a problem about something else, and a field duty are left alone.
    assert not rfi_review.by_others_kept(dict(keep, decision="reject"), wall)
    assert not rfi_review.by_others_kept(keep, {"issue": "Waterproofing by others is not named.", "element": "waterproofing"})
    assert not rfi_review.by_others_kept(keep, dict(wall, issue=wall["issue"] + " Verify in field."))
    assert not rfi_review.by_others_kept(keep, _WALL), "no party named in the problem: an ordinary keep"


# --- Dimensions printed as "SEE PLAN" (Leland RFI 002) ---


def _detail_sheet(rotation: int):
    """A detail drawn as a CAD sheet is: upright as DISPLAYED, whatever /Rotate says."""
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=1200, height=800)
    page.set_rotation(rotation)

    def put(x, y, text, size=8, turn=0):
        page.insert_text(fitz.Point(x, y) * page.derotation_matrix, text, fontsize=size, rotate=(rotation + turn) % 360)

    put(300, 200, "SEE PLAN")              # wall face to grid line
    put(300, 300, "T.O.C.")                # an elevation, not a dimension
    put(300, 312, "SEE PLAN")
    put(450, 250, "-SEE PLAN")             # a note's pointer
    put(600, 260, "SEE PLAN", turn=90)     # slab thickness, read sideways
    put(180, 452, "3", size=20)
    put(200, 450, "BASEMENT WALL DETAIL AT PIER", size=10)
    put(200, 470, "SCALE: 3/4\" = 1'-0\"")
    return doc, page


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_dimensions_printed_as_see_plan_are_listed_by_the_detail_under_them(rotation):
    doc, page = _detail_sheet(rotation)
    text = review_aids.deferred_dimensions(page, "S4.01")
    assert text is not None and "S4.01" in text
    assert "- detail 3 BASEMENT WALL DETAIL AT PIER: 2 (1 horizontal, 1 vertical)" in text


def test_a_sheet_with_no_deferred_dimension_gets_no_aid():
    import fitz

    page = fitz.open().new_page()
    page.insert_text((100, 100), "T.O.C.", fontsize=8)
    page.insert_text((100, 112), "SEE PLAN", fontsize=8)
    assert review_aids.deferred_dimensions(page, "S4.01") is None


def test_a_verdict_with_no_decision_field_is_read_from_its_shape():
    """Sonnet 5.5 left `decision` out of a whole batch; RFI 008 had its question written."""
    raw = json.dumps({"decisions": [
        {"index": 0, "reason": "Not printed anywhere.", "basis": "", "subject": "Wall size", "question": "What is the wall thickness?"},
        {"index": 1, "reason": "Generic.", "basis": "not_visible", "question": ""},
        {"index": 2, "reason": "Generic.", "basis": "", "question": ""},
        {"index": 3, "decision": "reject", "reason": "Shown on S4.10.", "basis": "", "question": "What is it?"},
    ]})
    d = rfi_review.parse_decisions(raw, 4)
    assert [d[i]["decision"] for i in range(4)] == ["keep", "reject", "reject", "reject"]


def test_verification_is_shown_the_aids_of_the_pages_it_reads():
    def ev(i, kind, page):
        return rfi_review.Evidence(id=f"ev{i}", kind=kind, document_id="d", page_number=page, combined_page_number=page,
                                   sheet_number=f"S{page}", side=None, bbox=None, text="x")
    evidence = {e.id: e for e in (ev(1, "text", 74), ev(2, "aid", 74), ev(3, "aid", 78), ev(4, "text", 25))}
    assert rfi_review.with_page_aids(["ev1", "ev4"], evidence) == ["ev1", "ev2", "ev4"]
    assert rfi_review.with_page_aids([], evidence) == []


def test_a_rejection_of_a_deferred_value_problem_must_show_the_value():
    """Leland RFI 002: "the details give the offset only as SEE PLAN, and the plans show none"."""
    problem = {"issue": "The wall-at-pier details give the offset only as 'SEE PLAN'. The plans show no pier offset dimensions.",
               "why": ""}
    unsupported = {"decision": "reject", "basis": "not_visible", "answeredBy": [],
                   "reason": "Nothing shown indicates an offset; the claim that plans lack offsets is not supported."}
    assert rfi_review.contested(unsupported, {"ev1"}, problem)
    # Citing evidence that prints the value settles it.
    printed = dict(unsupported, answeredBy=["ev1"], reason="S2.31-A prints the pier offset 1'-6\" from grid A3 (ev1).")
    assert not rfi_review.contested(printed, {"ev1"}, problem)
    # A problem not about a deferred value is judged as before.
    shown = dict(unsupported, reason="Nothing shown indicates an offset.")
    assert not rfi_review.contested(shown, {"ev1"}, {"issue": "The pier schedule lists no bells.", "why": ""})


def test_a_rejection_that_only_says_absence_is_unproven_is_contested_even_citing_evidence():
    """Leland RFI 009, verbatim: the recheck cited pier tops and conceded the walls' T.O.C. was never shown."""
    problem = {"issue": "Retaining wall T.O.C. is given as SEE PLAN in 10/S4.10.", "why": ""}
    for reason in ("The plans do print pier top elevations: S2.30-B shows (-26'-2\") on its piers. The evidence does not "
                   "show that the plans lack these values, so no gap is demonstrated.",
                   "Nothing shown establishes that the plans lack these values, so a gap is not demonstrated.",
                   "Nothing shown indicates an offset; the claim that plans lack offsets is not supported.",
                   # UT Law RFI 001: the absence first, then "which the evidence does not establish".
                   "S4.135 gives slopes; the missing-run claim rests on the plan not dimensioning the extents, "
                   "which the evidence does not establish.",
                   "The evidence does not establish that the extents are not dimensioned on S2.105."):
        decision = {"decision": "reject", "basis": "answered_elsewhere", "answeredBy": ["ev79"], "reason": reason}
        assert rfi_review.contested(decision, {"ev79"}, problem), reason
        assert rfi_review.contested(decision, {"ev79"}), reason  # the wording alone, whatever the problem
    # The absence named first, the doubt after it (UT Law RFI 001, verbatim).
    ramp = {"decision": "reject", "basis": "other", "answeredBy": ["ev5"],
            "reason": "The 8.33% slope labels are printed on the plan, and the plaza T.O.C. low and high values are "
                      "given. The missing-run claim rests on the plan not dimensioning the extents, which the "
                      "evidence does not establish, and the slope can be derived from the T.O.C. range."}
    assert rfi_review.contested(ramp, {"ev5"})
    # A rejection resting on a value shown, or calling a CONFLICT unproven, still stands.
    for reason in ("S2.105 dimensions the extents at 24'-0\", which the evidence shows.",
                   "The evidence does not establish a conflict or that note 8 applies to these wall footings."):
        decision = {"decision": "reject", "basis": "answered_elsewhere", "answeredBy": ["ev79"], "reason": reason}
        assert not rfi_review.contested(decision, {"ev79"}), reason
    # Specifications governing still stands, and so does a plain "not visible".
    assert not rfi_review.contested({"decision": "reject", "basis": "other", "answeredBy": [],
                                     "reason": "Per the specifications; nothing shows the plans lack it."}, set(), problem)


# The Leland review that proposed it read S8.02, whose column schedule sizes
# every column but five (those are `unsized_column` findings by location).
SEE_SCHEDULE = {
    "checkId": "CE-07-01-Q01", "kind": "missing",
    "element": "Concrete column sizes, T.O. column and T.O. pier for piers on S2.30-B",
    "issue": "The column details print size, T.O.C. and T.O. PIER as 'SEE PLAN' and column reinforcement as "
             "'SEE SCHEDULE'. The S2.30-B foundation plan prints pier marks and top of pier, but no column marks or "
             "sizes. It says only 'SEE COL SCHEDULE'.",
    "why": "Each source points to another for the needed value.",
}


def test_a_see_schedule_column_claim_is_answered_when_the_schedule_is_read():
    why = rfi_review.answered_by_column_schedule(SEE_SCHEDULE, ["S8.01", "S8.02"])
    assert why and "S8.01, S8.02" in why
    assert rfi_review.answered_by_column_schedule(SEE_SCHEDULE, []) is None  # no schedule among the sheets: it stands


def test_a_column_left_out_of_the_schedule_is_not_answered_by_it():
    left_out = {"checkId": "C01", "kind": "missing", "element": "Column at B3/BB",
                "issue": "The plan draws a column at B3/BB on pier P30-24; the column schedule has no size for it.",
                "why": ""}
    assert rfi_review.answered_by_column_schedule(left_out, ["S8.02"]) is None
    conflict = dict(SEE_SCHEDULE, kind="conflict")
    assert rfi_review.answered_by_column_schedule(conflict, ["S8.02"]) is None


def test_a_reader_never_sees_an_evidence_id():
    class Ev:
        def __init__(self, sheet):
            self.sheet_number = sheet

    evidence = {"ev12": Ev("S4.00"), "ev3": Ev(None)}
    assert rfi_review.readable("Detail 3 on ev12 gives 8\" (ev12, ev3).", evidence) == (
        'Detail 3 on S4.00 gives 8" (S4.00, the drawing).')
    assert rfi_review.readable("element at ev99", evidence) == "element at the drawing"  # an id never issued
    # A drawing's own tag is printed in capitals and stays: EV1 is a charger.
    assert rfi_review.readable("Charger EV1 at grid B/4 per ev12", evidence) == "Charger EV1 at grid B/4 per S4.00"
    assert rfi_review.readable("", evidence) == "" and rfi_review.readable(None, evidence) is None


def test_a_rejection_that_cites_another_drawing_but_concedes_the_value_is_contested():
    """Leland RFI 009, the re-check verbatim: slab elevations cited as the answer, the wall's top conceded."""
    problem = {"element": "Basement retaining wall top elevations", "issue": "T.O.C. is SEE PLAN on the wall details.",
               "location": "S4.10, S4.01, S4.02", "why": ""}
    decision = {"decision": "reject", "basis": "answered_elsewhere", "answeredBy": ["ev41", "ev40"],
                "reason": "The plans S2.31-A and S2.32-A print T/CONC and T/STRUC SLAB elevations, and the level "
                          "elevations are printed (B1 -14'-0\", B2 -23'-0\"). The plan sheets are shown, so a missing "
                          "elevation is not established. The wall top elevations are not stated for any specific wall.",
                "subject": "Basement retaining wall top elevations",
                "question": "What are the top-of-concrete elevations along the basement retaining walls?"}
    assert rfi_review.concedes_the_value(decision, problem)
    assert rfi_review.contested(decision, {"ev41", "ev40"}, problem)
    # Kept, it names where it is asked about.
    assert rfi_review.overruled(problem, decision)["question"].endswith("(S4.10, S4.01, S4.02)")
    # A sentence of absence about something else, or no claim the value is elsewhere: not a concession.
    other = dict(decision, reason="S2.31-A prints T.O.W. -4'-0\" at this wall (ev41). Slab joints are not shown.")
    assert not rfi_review.concedes_the_value(other, problem)
    casing = {"decision": "reject", "basis": "other", "answeredBy": [],
              "reason": "Permanent casing is not indicated anywhere, so nothing is shown as missing."}
    assert not rfi_review.concedes_the_value(casing, {"element": "Permanent pier casing"})


# --- A detail shows how an element is built, not where it is (Victaulic RFI 003) ---

_STEPS = {"checkId": "CE-04-05-Q01", "kind": "missing", "element": "Footing steps", "location": "S1.1A/S1.1B/S1.1C",
          "issue": "Plan note 13 defines a footing step symbol and says \"SEE 8/S3.1\". On S1.1A the steps appear as jogs "
                   "in the boxed elevation leaders. No dimension of step location from a grid is printed on the plan.",
          "why": "A value needed to place this element is not given."}
# The re-check's verdict, as Sonnet 5.5 returned it.
_STEPS_REJECT = {"decision": "reject", "basis": "not_visible", "confidence": "low", "priority": "normal",
                 "reason": "The evidence does not show that a step-location dimension is required. The boxed values on "
                           "the plan are footing top elevations, and note 13 sends the step itself to detail 8/S3.1.",
                 "subject": "Footing step location dimensions not given on plan",
                 "question": "Note 13 refers to detail 8/S3.1 for footing steps, and no grid dimension locates the steps "
                             "on the plan. Where along the footing does each step occur?"}


def test_a_location_question_rejected_by_pointing_at_a_detail_is_kept_low():
    assert rfi_review.place_unanswered(_STEPS_REJECT, _STEPS)
    kept = rfi_review.kept_for_placement(_STEPS, _STEPS_REJECT)
    assert kept["decision"] == "keep" and kept["confidence"] == "low"
    assert kept["question"] == _STEPS_REJECT["question"]  # the verifier's own, since it asks where
    # A verifier question about something else is replaced, and the sheet is named.
    other = rfi_review.kept_for_placement(_STEPS, dict(_STEPS_REJECT, question="What step height does 8/S3.1 require?"))
    assert "locate each one from the grids" in other["question"] and "S1.1A" in other["question"]


def test_a_detail_pointer_does_not_overrule_other_rejections():
    placed = rfi_review.place_unanswered
    # The verifier quoted the value: it found one.
    assert not placed(dict(_STEPS_REJECT, reason="Detail 3/S4.00 locates the step 4'-0\" from grid A."), _STEPS)
    assert not placed(dict(_STEPS_REJECT, reason="The plan gives a 4'-0\" offset to each step."), _STEPS)
    assert not placed(dict(_STEPS_REJECT, reason="This duplicates problem 0, which covers 8/S3.1."), _STEPS)
    assert not placed(dict(_STEPS_REJECT, reason="Step locations are to be verified in field per 8/S3.1."), _STEPS)
    assert not placed(dict(_STEPS_REJECT, reason="No detail is referenced; the plan shows it."), _STEPS)
    assert not placed(dict(_STEPS_REJECT, decision="keep"), _STEPS)
    # A size question: a detail can answer that, even when it names a place.
    size = dict(_STEPS, issue="The footing size at location B/4 is not given.", element="Footing")
    assert not placed(dict(_STEPS_REJECT, reason="Detail 1/S3.5 gives it."), size)
    assert not placed(_STEPS_REJECT, dict(_STEPS, kind="conflict"))


def test_a_location_question_rejected_by_quoting_a_size_is_kept_low():
    """Victaulic RFI 001: "no dimensions to grids" was rejected because S3.1
    gives the footing WIDTH — an answer about size, not place."""
    footings = {"checkId": "F02", "kind": "missing", "element": "", "location": "S1.1A",
                "issue": "Wall footings have no marks, no printed widths, no extents and no dimensions to grids. "
                         "They are shown only by top-of-footing elevation tags.", "why": ""}
    reject = {"decision": "reject", "basis": "answered_elsewhere", "subject": "", "question": "",
              "reason": "Wall footing width and reinforcement are given on the S3.1 wall sections (5, 6 and 7: 2'-6\" "
                        "wide with (4) #5 continuous). The missing marks and widths are not demonstrated."}
    assert rfi_review.place_unanswered(reject, footings)
    kept = rfi_review.kept_for_placement(footings, reject)
    assert kept["confidence"] == "low" and "elevation tags" not in kept["question"]
    assert kept["question"].startswith("Wall footings have no marks") and "S1.1A" in kept["question"]
    # A size question answered with a size stands.
    widths = dict(footings, issue="Wall footing widths are not printed.")
    assert not rfi_review.place_unanswered(reject, widths)


# --- Victaulic repeat runs (Nov 2026): three more ways the check step dropped a client RFI ---

def test_a_location_said_in_words_is_not_a_dimension():
    """RFI 013 was set aside in 3 of 3 runs: "the notes say to locate the bollards on
    each side of the overhead door … a locating rule is given, so the location is not missing"."""
    bollards = {"checkId": "CE-09-07-Q01", "kind": "missing", "element": "Pipe bollards", "location": "A1.1/A1.2",
                "issue": "Bollard locations are given only by note and leader at doors, with no grid dimension.",
                "why": ""}
    reject = {"decision": "reject", "basis": "other", "question": "", "subject": "",
              "reason": "The notes say to locate the 6\" pipe bollards on each side of the overhead door, and the "
                        "leaders point to the doors. A locating rule is given, so the location is not missing."}
    assert rfi_review.place_unanswered(reject, bollards)
    assert rfi_review.kept_for_placement(bollards, reject)["confidence"] == "low"
    # A distance, a duplicate or a label merely printed near something is not that shape.
    assert not rfi_review.place_unanswered(dict(reject, reason="Each side of the door, at a 2'-0\" offset from the jamb."), bollards)
    assert not rfi_review.place_unanswered(dict(reject, reason="Duplicates problem 0, each side of the door."), bollards)
    assert not rfi_review.place_unanswered(
        dict(reject, reason="The E1.3 label is a loose label near the equipment room."), bollards)


def test_where_a_run_starts_and_ends_is_a_place():
    """RFI 001: "the plans do not show which section applies to which wall run or its
    grid extents", rejected with section markers and footing widths."""
    footings = {"checkId": "F02", "kind": "missing", "element": "", "location": "S1.1A", "why": "",
                "issue": "The S3.1 sections give size, but the plans do not show which section applies to which "
                         "wall run or its grid extents."}
    reject = {"decision": "reject", "basis": "not_visible", "question": "", "subject": "",
              "reason": "Section cut markers 4, 5 and 6/S3.1 sit on the wall runs, and 2'-6\" and 2'-0\" footing "
                        "widths are given in the sections."}
    assert rfi_review.place_unanswered(reject, footings)


def test_a_rejection_resting_on_evidence_it_was_not_shown_is_contested():
    """RFI 005 was set aside after its re-check: "cannot be settled from the evidence shown",
    and "the base plate size is on S3.2, which is not among the evidence shown"."""
    plate = {"checkId": "CE-04-10-Q02", "kind": "missing", "element": "Base plates", "issue": "Plate size is not given.",
             "why": "", "evidenceIds": []}
    for reason in ("The S3.2 text shown names BP1, BP2 and BP3 without any plate dimensions. Whether the sizes are "
                   "missing from the project cannot be settled from the evidence shown.",
                   "The base plate size is on S3.2, which is not among the evidence shown.",
                   "The base plate size is covered by the BP detail references on S3.2.",
                   # 9502 C600 (bidder Q13): a box curb detail no plan points to.
                   "No callout names it, but it might be used elsewhere, for example on sheets not shown."):
        assert rfi_review.contested({"decision": "reject", "basis": "other", "answeredBy": ["ev3"], "reason": reason},
                                    {"ev3"} if "covered" not in reason else set(), plate), reason
    # "Covered by problem 1" is a duplicate, not a value on another drawing.
    assert not rfi_review.contested(
        {"decision": "reject", "basis": "other", "answeredBy": [], "reason": "This is covered by problem 1."}, set(), plate)


def test_located_by_the_grid_does_not_answer_a_pier_at_a_wall():
    """Leland RFI 002, set aside twice: piers under the core walls have no centre dimension,
    and verification answered that the grid places them, measuring nothing."""
    piers = {"checkId": "CE-03-01-Q05", "kind": "missing", "element": "Drilled piers", "location": "S2.30-B", "why": "",
             "issue": "Where a pier sits under a wall, the pier centre is not separately dimensioned. No dimension "
                      "locates it from the grid."}
    reject = {"decision": "reject", "basis": "not_visible", "question": "", "subject": "",
              "reason": "Pier locations are set by grid intersections. Piers under walls are located by the grid."}
    assert rfi_review.place_unanswered(reject, piers)
    # A distance quoted, or a problem whose element really sits on the grid, stands.
    assert not rfi_review.place_unanswered(dict(reject, reason="Located by the grid: 2'-6\" from grid B6."), piers)
    on_grid = dict(piers, issue="Column footings sit at gridline intersections. No bolt group dimensions to grids are given.")
    assert not rfi_review.place_unanswered(
        dict(reject, reason="The footing marks sit on gridlines, so the bolt groups are located by the grid."), on_grid)


def test_a_rejection_that_doubts_a_missing_value_and_brings_nothing_new_is_contested():
    """UT Law RFI 001, set aside on S2.105 in a second wording ("not clearly supported", "can be
    derived"), over the same labels the problem itself quoted."""
    ramp = {"checkId": "FL04", "kind": "missing", "element": "Plaza deck slope run and direction",
            "issue": "The plan prints 'slp DN 8.33%' and the low and high T.O.C. elevations. It gives no legible "
                     "horizontal run, and the direction is given only as 'DN'.", "evidenceIds": ["ev4"]}
    doubt = {"decision": "reject", "basis": "other", "answeredBy": ["ev4"],
             "reason": "The slope is printed on the plan as 'slp DN 8.33%' with low and high T.O.C. points, and the "
                       "plan shows the extent of the zone. The claim that no run is given is not clearly supported, "
                       "and the run can be derived from the percentage and the elevation change."}
    assert rfi_review.contested(doubt, {"ev4"}, ramp)
    # Citing ANOTHER shown drawing, or quoting a value the problem did not have, is an answer.
    assert not rfi_review.contested(dict(doubt, answeredBy=["ev4", "ev9"]), {"ev4", "ev9"}, ramp)
    quoted = dict(doubt, reason="The claim that no run is given is not supported: S2.105 dimensions the ramp 36'-0\".")
    assert not rfi_review.contested(quoted, {"ev4"}, ramp)
    # An answer with no doubt in it stands, as does a not-visible rejection and a conflict problem.
    summed = dict(doubt, reason="No problem is shown: 18'-10 1/2\" + 2'-3\" = 21'-1 1/2\" as printed.")
    assert not rfi_review.contested(summed, {"ev4"}, dict(ramp, issue="G to G.9 18'-10 1/2\", G.9 to H 2'-3\"."))
    assert not rfi_review.contested(dict(doubt, basis="not_visible"), {"ev4"}, ramp)
    assert not rfi_review.contested(doubt, {"ev4"}, dict(ramp, kind="conflict"))


def _floor_ev(i, page, sheet, kind="text"):
    return rfi_review.Evidence(id=f"ev{i}", kind=kind, document_id="d", page_number=page, combined_page_number=page,
                               sheet_number=sheet, side=None, bbox=None, text="")


def test_a_plan_of_another_floor_is_not_evidence_about_this_one():
    """UT Law, a review of S2.105 (Level 5): "S2.105's overall 190'-0\" differs from A3.05's 165'-11\"",
    and A3.05 is the Level 6 plan."""
    floors = {("d", 1): (frozenset({"LEVEL 5"}), "plan"), ("d", 2): (frozenset({"LEVEL 6"}), "plan"),
              ("d", 3): (frozenset(), "section"), ("d", 4): (frozenset({"LEVEL 1", "LEVEL 5"}), "enlarged_plan"),
              ("d", 5): (frozenset({"LEVEL 5"}), "plan")}
    scope = {"pages": [{"role": "side:0", "documentId": "d", "pageNumber": 1},
                       {"role": "side:1", "documentId": "d", "pageNumber": 3},
                       {"role": "related", "documentId": "d", "pageNumber": 2}]}
    here = rfi_review.target_floors(scope, floors)
    assert here == {"LEVEL 5"}
    evidence = {e.id: e for e in (_floor_ev(1, 1, "S2.105"), _floor_ev(2, 2, "A3.05"), _floor_ev(3, 3, "S4.135"),
                                  _floor_ev(4, 4, "S2.201"), _floor_ev(5, 5, "A3.04"))}
    kept = {"subject": "Overall dimension", "question": "S2.105 shows 190'-0\" where A3.05 shows 165'-11\". Which governs?"}
    # A conflict built on the other floor's plan is rejected, by the wording or by losing its second source.
    conflict = {"kind": "conflict", "evidenceIds": ["ev1", "ev2"]}
    _, why = rfi_review.off_floor(conflict, kept, evidence, floors, here)
    assert why and "A3.05 (LEVEL 6)" in why
    _, why = rfi_review.off_floor(conflict, {"subject": "Overall", "question": "Which overall governs?"},
                                  evidence, floors, here)
    assert why and "one source left" in why
    # Only the other floor's plan to stand on: rejected.
    _, why = rfi_review.off_floor({"kind": "missing", "evidenceIds": ["ev2"]}, {"subject": "x", "question": "y?"},
                                  evidence, floors, here)
    assert why and "only drawing evidence" in why
    # A finding that merely also cites it keeps standing, without it.
    trimmed, why = rfi_review.off_floor({"kind": "missing", "evidenceIds": ["ev1", "ev2"]},
                                        {"subject": "Slope extent", "question": "Where are the low points?"},
                                        evidence, floors, here)
    assert why is None and trimmed["evidenceIds"] == ["ev1"]
    # The same floor, a plan drawn for several floors including this one, and a section are never off-floor.
    same = {"kind": "conflict", "evidenceIds": ["ev1", "ev5", "ev4", "ev3"]}
    assert rfi_review.off_floor(same, kept, evidence, floors, here) == (same, None)
    # No named plan with a floor read: the rule does not apply.
    assert rfi_review.off_floor(conflict, kept, evidence, floors, frozenset()) == (conflict, None)
    # Naming a Level 5 and a Level 6 plan on purpose makes both this review's floors.
    both = dict(scope, pages=scope["pages"] + [{"role": "side:2", "documentId": "d", "pageNumber": 2}])
    assert rfi_review.target_floors(both, floors) == {"LEVEL 5", "LEVEL 6"}


def test_a_foundation_plan_with_no_floor_read_is_the_lowest_floor():
    """UT Law, 26 Nov: S1.102 "Foundation Pier Layout Plan" has no level read, so a Level 5 review of S2.105
    raised two "column sizes differ between S2.105 and S1.102" drafts — sizes change down a building on purpose."""
    rows = [("d", 1, ["LEVEL 5"], "LEVEL 5", "plan", "Forming Plan - Level 5"),
            ("d", 2, [], None, "plan", "Foundation Pier Layout Plan"),
            ("d", 3, ["LEVEL 1"], "LEVEL 1", "plan", "Foundation Plan - Level 1"),
            ("d", 4, [], None, "detail", "Typical Pile Cap Details"),
            ("d", 5, [], None, "plan", "Key Plan"),
            ("d", 6, ["LEVEL B1"], "LEVEL B1", "plan", "Basement Plan")]
    keys = {("d", n) for n in range(1, 7)}
    floors = rfi_review.floors_of_rows(rows, keys)
    assert floors[("d", 2)] == (frozenset({"LEVEL B1"}), "plan")      # the lowest floor any plan names
    assert floors[("d", 4)] == (frozenset(), "detail")                # a detail stays floorless
    assert floors[("d", 5)] == (frozenset(), "plan")                  # a plan not titled foundation stays unknown
    no_basement = rfi_review.floors_of_rows(rows[:5], keys)
    assert no_basement[("d", 2)][0] == {"LEVEL 1"}
    # With no numbered floor anywhere it stays unknown, never guessed.
    assert rfi_review.floors_of_rows([rows[1]], keys)[("d", 2)][0] == frozenset()
    # The draft itself: S2.105 (Level 5) against S1.102 — rejected; a Level 1 review keeps it.
    evidence = {e.id: e for e in (_floor_ev(1, 1, "S2.105"), _floor_ev(2, 2, "S1.102"))}
    draft = {"kind": "conflict", "evidenceIds": ["ev1", "ev2"]}
    wording = {"subject": "Column mark sizes differ between S2.105 and S1.102", "question": "Which size governs?"}
    _, why = rfi_review.off_floor(draft, wording, evidence, no_basement, frozenset({"LEVEL 5"}))
    assert why and "S1.102 (LEVEL 1)" in why
    evidence[_floor_ev(3, 3, "S1.101").id] = _floor_ev(3, 3, "S1.101")
    level_one = {"kind": "conflict", "evidenceIds": ["ev3", "ev2"]}
    assert rfi_review.off_floor(level_one, wording, evidence, no_basement, frozenset({"LEVEL 1"})) == (level_one, None)


def test_a_symbol_note_pointing_at_its_detail_is_not_a_deferral():
    # Victaulic S1.1A note 13: "-(/)- INDICATES FOOTING STEP, SEE 8/S3.1". The plans print the
    # top-of-footing elevation in a boxed tag either side of every step, and the verifier said so.
    from rfi_review import contested, deferral_claim, overruled
    problem = {"kind": "missing", "element": "Wall footing steps", "evidenceIds": ["ev1", "ev2"],
               "issue": "Plan note 13 says the footing step symbol marks a footing step (see 8/S3.1). "
                        "The step locations are not dimensioned from the grid lines.",
               "location": "S1.1A"}
    assert deferral_claim(problem["issue"]) == ""
    verdict = {"decision": "reject", "basis": "other", "answeredBy": ["ev1"],
               "reason": "The plan crops show step symbols and elevation tags at drawn locations."}
    assert not contested(verdict, {"ev1", "ev2"}, problem)
    kept = overruled(problem, {"decision": "reject"})
    assert "not dimensioned from the grid lines" in kept["question"]


def test_a_value_given_only_as_a_reference_is_still_a_deferral():
    from rfi_review import deferral_claim
    issue = "Detail 10/S4.10 gives the wall T.O.C. as 'SEE PLAN' but the plan gives only slab elevations."
    assert deferral_claim(issue) == issue
    # A symbol sentence whose pointer is to the PLAN, not to a detail, still defers.
    assert deferral_claim("The section symbol shows T.O.C. SEE PLAN.") != ""


def test_a_symbol_note_that_refers_to_its_detail_is_not_a_deferral_either():
    # The 26 Nov run on the user's PC: "Plan note 13 says the step symbol marks a footing step and refers to
    # 8/S3.1." was kept as "… Please provide it, or confirm which drawing shows it."
    from rfi_review import deferral_claim, overruled
    issue = ("Plan note 13 says the step symbol marks a footing step and refers to 8/S3.1. No dimension "
             "locates each step from the grid lines.")
    assert deferral_claim(issue) == ""
    kept = overruled({"element": "Wall footing steps", "location": "S1.1A", "issue": issue}, {"decision": "reject"})
    assert "provide it" not in kept["question"]
    assert kept["question"].startswith("No dimension locates each step from the grid lines. Please locate each one")
    # A value deferred by "refers to the plan" is still a deferral.
    assert deferral_claim("Detail 10 gives the T.O.C. as a note that refers to the plan.") != ""


def test_a_value_the_plan_prints_settles_a_deferral_made_on_the_details():
    # Victaulic, 27 Nov on the user's PC: "The S3.1 sections say 'FIN GRADE VARIES' and 'SEE PLAN'", citing
    # S3.1 and S1.1A; the verifier cited S1.1A's boxed footing elevations and the rule threw that away.
    from rfi_review import contested, overruled
    problem = {"kind": "missing", "element": "Footing step elevations vs finished grade",
               "issue": "The S3.1 sections say 'FIN GRADE VARIES' and 'SEE PLAN'.", "evidenceIds": ["ev1", "ev2"]}
    verdict = {"decision": "reject", "basis": "answered_elsewhere", "answeredBy": ["ev2"],
               "reason": "The plan gives boxed footing elevations."}
    sheets = {"ev1": "S3.1", "ev2": "S1.1A"}
    assert not contested(verdict, {"ev1", "ev2"}, problem, sheets)
    # Citing only the sheet that defers still settles nothing.
    assert contested(dict(verdict, answeredBy=["ev1"]), {"ev1", "ev2"}, problem, sheets)
    kept = overruled(problem, {"decision": "reject"})
    assert "Please give the value for the footing step elevations vs finished grade, or confirm" in kept["question"]


def test_an_elevation_problem_naming_the_step_locations_is_not_a_where_problem():
    # Victaulic, 27 Nov on the user's PC: kept as "No elevation pair is tied to the step locations on the plans.
    # Please locate each one from the grids." S1.1A gives a boxed elevation either side of every step.
    steps = {"checkId": "CE-04-05-Q03", "kind": "missing", "element": "Footing step top-of-footing elevations",
             "location": "S3.1, S1.1A", "why": "",
             "issue": "Detail 8/S3.1 gives no elevations. No elevation pair is tied to the step locations on the plans."}
    reject = {"decision": "reject", "basis": "other", "question": "", "subject": "",
              "reason": "Note 13 sends the step to detail 8/S3.1, and the plans give boxed footing elevations either side."}
    assert not rfi_review.place_unanswered(reject, steps)
    # The where-problem it resembles still is one.
    assert rfi_review.place_unanswered(reject, dict(steps, issue="No dimension locates each step from the grid lines."))


def test_a_kept_elevation_problem_says_what_it_asks_for():
    # Victaulic, 27 Nov: "...so it cannot be checked that the steps keep frost cover. Please provide it, or ..."
    problem = {"element": "Footing step elevations vs finished grade", "location": "S1.1A",
               "issue": "No Civil grade is tied to the footing steps. No elevation pair is tied to the step locations."}
    kept = rfi_review.overruled(problem, {"decision": "reject"})
    assert "Please provide the missing information for the footing step elevations vs finished grade" in kept["question"]
    assert "locate each one" not in kept["question"]


def test_finishing_keeps_the_library_element_it_was_handed():
    """`element` was reused for the element's NAME, so saving a code finding crashed a review whose
    calls were already paid for (navy-tower wall openings, 25 Dec)."""
    tree = ast.parse(inspect.getsource(rfi_review._finish))
    names = [n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    assert names.count("element") == 1
