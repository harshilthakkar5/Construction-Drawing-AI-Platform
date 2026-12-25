"""The rfi-review job: the parsers, the rules a model is not trusted with, the
crop geometry — and, when a database is available, the whole job against real
SQL and the client's own drawings, with the model stubbed.

The stub is not a shortcut around the model; it is how the tests say what the
job must do with ANY reply: an id it never issued is dropped, a conflict on
one page is rejected, a question naming a number nothing showed is rejected,
and a call that fails is a failed run, never "no RFIs found".
"""

import json
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import fitz  # noqa: E402
import pytest  # noqa: E402

import rfi_review  # noqa: E402
from rfi_review import Evidence  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "apps/api/prisma/schema.prisma"
LLM_TS = ROOT / "apps/api/src/llm.ts"
# The client's S2.105 / A3.01 set (page 2 is /Rotate 90). Not checked in.
CLIENT_PDF = Path(os.environ.get("RFI_REVIEW_TEST_PDF") or "/nonexistent")


def ev(eid: str, kind: str = "text", page: int = 1, text: str = "", doc: str = "d") -> Evidence:
    return Evidence(
        id=eid,
        kind=kind,
        document_id=doc,
        page_number=page,
        combined_page_number=page,
        sheet_number=f"S{page}",
        side=None,
        bbox={"x": 0, "y": 0, "width": 10, "height": 10},
        chunk_id=None if kind in ("page", "crop") else f"c-{eid}",
        text=text,
    )


# --- mirrors ---------------------------------------------------------------------


def test_the_review_model_defaults_match_the_api_estimate():
    """The plan screen prices the model llm.ts resolves; the worker runs the one
    this module resolves. A drift shows one model's price for another's work."""
    ts = LLM_TS.read_text()
    claude = re.search(r'DEFAULT_RFI_REVIEW_MODEL\s*=\s*"([^"]+)"', ts).group(1)
    gemini = re.search(r'DEFAULT_RFI_REVIEW_GEMINI_MODEL\s*=\s*"([^"]+)"', ts).group(1)
    src = (ROOT / "workers/src/rfi_review.py").read_text()
    assert f'"RFI_REVIEW_MODEL", "{claude}"' in src
    assert f'"RFI_REVIEW_GEMINI_MODEL", "{gemini}"' in src
    for var in ("RFI_REVIEW_MODEL", "RFI_REVIEW_GEMINI_MODEL"):
        assert var in ts


def test_statuses_match_the_enum():
    body = re.search(r"enum RfiReviewStatus \{([^}]*)\}", SCHEMA.read_text()).group(1)
    values = [line.strip() for line in body.splitlines() if line.strip() and not line.strip().startswith("//")]
    assert tuple(values) == rfi_review.STATUSES


def test_every_check_the_catalogue_has_is_known_to_the_worker():
    assert len(rfi_review.CHECKS) == 17
    assert {"G01", "G02", "F04", "C01", "C03", "B03"} <= set(rfi_review.CHECKS)


# --- parsing ---------------------------------------------------------------------


def test_an_observation_citing_an_id_the_server_never_issued_is_dropped():
    raw = json.dumps(
        {
            "observations": [
                {"checkId": "C01", "statement": "C-6 at 3/C", "evidenceIds": ["ev1", "ev77"]},
                {"checkId": "C01", "statement": "C-7 at 4/C", "evidenceIds": ["ev77"]},
                {"checkId": "X9", "statement": "?", "evidenceIds": ["ev1"]},
            ]
        }
    )
    got, dropped = rfi_review.parse_observations(raw, {"ev1", "ev2"}, {"C01"})
    assert [o["evidenceIds"] for o in got] == [["ev1"]]
    assert dropped == 2


def test_no_json_is_none_and_an_empty_list_is_an_answer():
    assert rfi_review.parse_observations("I could not read the drawing.", {"ev1"}, {"C01"}) is None
    assert rfi_review.parse_observations('```json\n{"observations": []}\n```', {"ev1"}, {"C01"}) == ([], 0)


def test_a_candidate_needs_a_known_kind_and_evidence():
    raw = json.dumps(
        {
            "candidates": [
                {"checkId": "C01", "kind": "conflict", "issue": "x", "evidenceIds": ["ev1", "ev2"]},
                {"checkId": "C01", "kind": "opinion", "issue": "x", "evidenceIds": ["ev1"]},
                {"checkId": "C01", "kind": "missing", "issue": "x", "evidenceIds": []},
            ]
        }
    )
    got, dropped = rfi_review.parse_candidates(raw, {"ev1", "ev2"}, {"C01"})
    assert len(got) == 1
    assert dropped == ["no known kind of problem (x)", "no evidence from the observations (x)"]


def test_a_problem_under_a_made_up_question_goes_to_the_observation_it_rests_on():
    # Sonnet 5.6 numbered its five problems C01..C05 on a review asking CE-04-08 only, and all were lost.
    observations = [
        {"checkId": "Q01", "evidenceIds": ["ev53", "ev82"]},
        {"checkId": "Q01", "evidenceIds": ["ev49", "ev1", "ev73"]},
        {"checkId": "U03", "evidenceIds": ["ev54", "ev50", "ev73"]},
        {"checkId": "Q02", "evidenceIds": ["ev50", "ev49"]},
    ]
    known = {e for o in observations for e in o["evidenceIds"]}
    raw = json.dumps({"candidates": [
        {"checkId": "C01", "kind": "conflict", "issue": "stoop", "evidenceIds": ["ev54", "ev50", "ev73"]},
        {"checkId": "C02", "kind": "missing", "issue": "thickness", "evidenceIds": ["ev53", "ev82", "ev49", "ev73"]},
        {"checkId": ["C03"], "kind": "missing", "issue": "top", "evidenceIds": ["ev50", "ev49"]},
        {"checkId": "Q02", "kind": "missing", "issue": "own id stands", "evidenceIds": ["ev53", "ev82"]},
    ]})
    got, dropped = rfi_review.parse_candidates(raw, known, {"Q01", "Q02", "U03"}, observations)
    assert [c["checkId"] for c in got] == ["U03", "Q01", "Q02", "Q02"] and dropped == []
    # With nothing to file it under it is still dropped, and says why.
    assert rfi_review.parse_candidates(raw, known, {"Z9"}, observations)[1][0] == "no question of this review (stoop)"


def test_the_reasoning_example_shows_a_question_of_this_run():
    prompt = rfi_review.reasoning_system(["G02", "F04"])
    assert '"checkId": "G02"' in prompt and '"checkId": "C01"' not in prompt


def test_a_problem_given_two_verdicts_gets_neither():
    raw = json.dumps(
        {
            "decisions": [
                {"index": 0, "decision": "keep", "subject": "a", "question": "b"},
                {"index": 0, "decision": "reject"},
                {"index": 1, "decision": "keep", "subject": "a", "question": "b"},
                {"index": 5, "decision": "keep"},
                {"index": True, "decision": "keep"},
            ]
        }
    )
    got = rfi_review.parse_decisions(raw, 2)
    assert set(got) == {1}


# --- the rules the model is not trusted with --------------------------------------


def _decision(**over) -> dict:
    base = {"decision": "keep", "subject": "Column C-6 at 3/C", "question": "Which is right?", "why": "",
            "priority": "normal", "confidence": "medium", "reason": ""}
    base.update(over)
    return base


def test_a_description_cannot_be_the_only_support():
    evidence = {"ev1": ev("ev1", "description", 1, "C-6 at 3/C"), "ev2": ev("ev2", "description", 2, "C-6")}
    cand = {"checkId": "C01", "kind": "missing", "element": "", "location": "", "evidenceIds": ["ev1", "ev2"]}
    assert "description" in rfi_review.guard(cand, _decision(), evidence, [])
    evidence["ev3"] = ev("ev3", "text", 2, "C-6 at 3/C")
    cand["evidenceIds"].append("ev3")
    assert rfi_review.guard(cand, _decision(), evidence, []) is None


def test_a_conflict_needs_two_pages():
    evidence = {"ev1": ev("ev1", "text", 1, "C-6 at 3/C"), "ev2": ev("ev2", "crop", 1)}
    cand = {"checkId": "C01", "kind": "conflict", "element": "", "location": "", "evidenceIds": ["ev1", "ev2"]}
    assert "two sources" in rfi_review.guard(cand, _decision(), evidence, [])
    evidence["ev3"] = ev("ev3", "page", 2)
    cand["evidenceIds"].append("ev3")
    assert rfi_review.guard(cand, _decision(), evidence, []) is None


def test_the_question_may_not_introduce_a_number_or_a_mark():
    evidence = {"ev1": ev("ev1", "text", 1, "COLUMN C-6 AT GRID 3/C"), "ev2": ev("ev2", "crop", 2)}
    cand = {"checkId": "C01", "kind": "conflict", "element": "", "location": "", "evidenceIds": ["ev1", "ev2"]}
    assert "14" in rfi_review.guard(cand, _decision(question="Is C-6 a 14 x 30 column?"), evidence, [])
    assert "C-9" in rfi_review.guard(cand, _decision(question="Is it C-9?"), evidence, [])


def test_the_question_may_name_what_a_search_showed_verification():
    """Victaulic RFI 005: base plates BP1/BP2 are printed on S3.2, which the
    review searched and showed the verifier; the kept question named them."""
    evidence = {"ev1": ev("ev1", "text", 1, "PIER 2'-2\" X 2'-5\" HOLD"), "ev2": ev("ev2", "text", 2, "BASE PLATE (BP1)")}
    cand = {"checkId": "C01", "kind": "missing", "element": "", "location": "", "evidenceIds": ["ev1"]}
    question = _decision(subject="Base plate size not shown", question="What are the base plate sizes (BP1)?")
    assert "BP1" in rfi_review.guard(cand, question, evidence, [])
    cand["searched"] = ["ev2", "ev99"]  # an id the run never issued is ignored
    assert rfi_review.guard(cand, question, evidence, []) is None


def test_a_member_size_is_checked_digit_by_digit():
    """The digits in W14x90 touch letters, which the scan's number pattern
    skips — so a size nothing showed would pass unchecked."""
    evidence = {"ev1": ev("ev1", "text", 1, "COLUMN C-6 AT GRID 3/C"), "ev2": ev("ev2", "crop", 2)}
    cand = {"checkId": "C01", "kind": "conflict", "element": "", "location": "", "evidenceIds": ["ev1", "ev2"]}
    assert rfi_review.guard(cand, _decision(question="Should C-6 be a W14x90 at 3/C?"), evidence, []) is not None
    evidence["ev1"].text += " W14X90"
    assert rfi_review.guard(cand, _decision(question="Should C-6 be a W14x90 at 3/C?"), evidence, []) is None


def test_a_thousands_comma_is_one_number_not_two():
    """Leland: the mix table prints 4500 and the question said "4,500 psi" — read
    as "4" and "500", it was rejected for a number the drawing does print."""
    assert rfi_review.grounded("Is it 4,500 psi?", "DRILLED PIERS 4500")[0]
    assert rfi_review.grounded("Is it 4500 psi?", "DRILLED PIERS 4,500")[0]
    assert not rfi_review.grounded("Is it 4,500 psi?", "DRILLED PIERS 4000")[0]
    assert not rfi_review.grounded("Is it 500 psi?", "DRILLED PIERS 4,500")[0]  # still not a free 500


def test_what_discovery_saw_in_an_image_can_be_quoted():
    """The only record of what a crop SHOWS is the observation made from it, so
    a number read there is grounded — but only for a candidate citing it."""
    evidence = {"ev1": ev("ev1", "text", 1, "COLUMN C-6 AT GRID 3/C"), "ev2": ev("ev2", "crop", 2)}
    obs = [{"checkId": "C01", "statement": "the close-up shows C-6 (14 x 30)", "evidenceIds": ["ev2"],
            "element": "", "location": ""}]
    cand = {"checkId": "C01", "kind": "conflict", "element": "", "location": "", "evidenceIds": ["ev1", "ev2"]}
    assert rfi_review.guard(cand, _decision(question="Is C-6 14 x 30 at 3/C?"), evidence, obs) is None
    cand["evidenceIds"] = ["ev1", "ev9"]
    evidence["ev9"] = ev("ev9", "page", 3)
    assert rfi_review.guard(cand, _decision(question="Is C-6 14 x 30 at 3/C?"), evidence, obs) is not None


def test_the_fingerprint_is_the_issue_not_its_wording():
    evidence = {"ev1": ev("ev1", "text", 1, "COLUMN C-6 AT GRID 3/C"), "ev2": ev("ev2", "crop", 2),
                "ev3": ev("ev3", "description", 3, "C-6")}
    a = {"checkId": "C01", "kind": "conflict", "element": "Column C-6", "location": "3/C", "evidenceIds": ["ev1", "ev2"]}
    b = dict(a, element="column c6 ", evidenceIds=["ev2", "ev1", "ev3"])
    assert rfi_review.fingerprint(a, evidence, []) == rfi_review.fingerprint(b, evidence, [])
    assert rfi_review.fingerprint(a, evidence, []) != rfi_review.fingerprint(dict(a, kind="missing"), evidence, [])
    assert rfi_review.fingerprint(a, evidence, []) != rfi_review.fingerprint(dict(a, checkId="C02"), evidence, [])


# --- crops -----------------------------------------------------------------------


def test_a_crop_is_padded_to_a_minimum_and_clamped_to_the_page():
    page = fitz.Rect(0, 0, 1000, 800)
    box = rfi_review.crop_box({"x": 5, "y": 5, "width": 10, "height": 10}, page)
    assert box.x0 == 0 and box.y0 == 0
    assert box.width >= rfi_review.CROP_MIN_PT / 2
    wide = rfi_review.crop_box({"x": 100, "y": 100, "width": 400, "height": 20}, page)
    assert wide.width == pytest.approx(400 + 2 * rfi_review.CROP_PAD_PT)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_a_crop_frames_its_chunk_at_every_rotation(monkeypatch, rotation):
    """Chunk boxes are in the unrotated page; rendering is in the displayed one.
    Whatever region is rendered must contain the words the chunk was cut from."""
    doc = fitz.open()
    page = doc.new_page(width=1200, height=800)
    page.insert_text((700, 600), "COLUMN C-6 (14 x 30)", fontsize=12)
    page.set_rotation(rotation)
    word = [w for w in page.get_text("words") if w[4] == "C-6"][0]
    bbox = {"x": word[0], "y": word[1], "width": word[2] - word[0], "height": word[3] - word[1]}
    shown: list[fitz.Rect] = []

    import vlm

    monkeypatch.setattr(vlm, "render", lambda p, edge: b"png")
    monkeypatch.setattr(vlm, "render_crop", lambda p, rect, edge: shown.append(rect) or b"png")
    scope = {
        "sides": [{"label": "S1", "pageIds": ["p"]}],
        "pages": [{"pageId": "p", "documentId": "d", "pageNumber": 1, "combinedPageNumber": 1,
                   "sheetNumber": "S1", "visual": True, "crops": [{"chunkId": "c", "bbox": bbox}]}],
        "chunks": [],
    }
    items = rfi_review.image_evidence(scope, lambda d, n: page, start=1)
    assert [e.kind for e in items] == ["page", "crop"]
    assert items[1].side == "S1" and items[1].chunk_id == "c"
    back = fitz.Rect(shown[0] * page.derotation_matrix).normalize()
    assert "C-6" in page.get_text("text", clip=back)
    stored = items[1].bbox
    assert "C-6" in page.get_text("text", clip=fitz.Rect(stored["x"], stored["y"], stored["x"] + stored["width"],
                                                         stored["y"] + stored["height"]))


# --- the whole job, against a real database ----------------------------------------

TEST_DB = os.environ.get("RFI_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(
    not TEST_DB or not CLIENT_PDF.exists(),
    reason="set RFI_TEST_DATABASE_URL to a migrated database (and RFI_REVIEW_TEST_PDF to the S2.105/A3.01 set)",
)


@pytest.fixture
def database(monkeypatch):
    import config
    import db
    import llm
    import rfi_scan
    import storage

    monkeypatch.setattr(config, "DATABASE_URL", TEST_DB)
    monkeypatch.setattr(db, "_pool", None)
    monkeypatch.setattr(db, "_pool_unavailable", True)
    monkeypatch.setattr(rfi_scan, "_redis", False)
    monkeypatch.setattr(rfi_review, "HEARTBEAT_SECONDS", 0.05)
    monkeypatch.setattr(rfi_review, "CALL_RETRY_DELAYS", (0.01, 0.01))
    monkeypatch.setattr(storage, "download_to_file", lambda key, path: shutil.copy(CLIENT_PDF, path))
    monkeypatch.setattr(llm, "available", lambda provider: True)
    stored: dict[str, bytes] = {}
    monkeypatch.setattr(storage, "put_bytes", lambda key, data, content_type: stored.__setitem__(key, data))
    db.stored_images = stored
    return db


def _chunks_of(page: fitz.Page, limit: int) -> list[dict]:
    """Real text blocks off the client sheet, in the unrotated space chunks use."""
    out = []
    for b in page.get_text("blocks"):
        text = b[4].strip()
        if len(text) > 20:
            out.append({"text": text, "bbox": {"x": b[0], "y": b[1], "width": b[2] - b[0], "height": b[3] - b[1]}})
        if len(out) == limit:
            break
    return out


def _seed(db, checks=("G01", "C01"), limits: dict | None = None) -> dict:
    project, document, user = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    pdf = fitz.open(CLIENT_PDF)
    sheets = [("S2.105", "structural"), ("A3.01", "architectural")]
    scope = {"sides": [], "pages": [], "chunks": []}
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO users (id, email, name, \"passwordHash\") VALUES (%s, %s, 'review test', 'x')",
            (user, f"{user}@test.invalid"),
        )
        conn.execute('INSERT INTO projects (id, name, "ownerId") VALUES (%s, \'rfi review test\', %s)', (project, user))
        conn.execute(
            'INSERT INTO documents (id, "projectId", filename, "spacesKey", pages, status) '
            "VALUES (%s, %s, 'set.pdf', 'k', 2, 'completed')",
            (document, project),
        )
        for n, (sheet, discipline) in enumerate(sheets, start=1):
            page_id = str(uuid.uuid4())
            conn.execute(
                'INSERT INTO pages (id, "documentId", "pageNumber", "combinedPageNumber", "sheetNumber", discipline) '
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (page_id, document, n, n, sheet, discipline),
            )
            crops = []
            for i, c in enumerate(_chunks_of(pdf[n - 1], 4)):
                chunk_id = str(uuid.uuid4())
                conn.execute(
                    'INSERT INTO chunks (id, "pageId", text, bbox, "tokenCount", kind) VALUES (%s, %s, %s, %s, 20, \'text\')',
                    (chunk_id, page_id, c["text"], json.dumps(c["bbox"])),
                )
                scope["chunks"].append({"chunkId": chunk_id, "pageId": page_id, "kind": "text", "text": c["text"],
                                        "bbox": c["bbox"], "tokenCount": 20, "score": 1 / (60 + i)})
                if i == 0:
                    crops.append({"chunkId": chunk_id, "bbox": c["bbox"]})
            scope["sides"].append({"label": sheet, "pageIds": [page_id]})
            scope["pages"].append({"pageId": page_id, "documentId": document, "pageNumber": n,
                                   "combinedPageNumber": n, "sheetNumber": sheet, "discipline": discipline,
                                   "pdfWidth": None, "pdfHeight": None, "role": f"side:{n - 1}",
                                   "visual": True, "crops": crops})
        run_id = str(uuid.uuid4())
        conn.execute(
            'INSERT INTO rfi_review_runs (id, "projectId", "createdById", target, "checkIds", status, provider, '
            '"thinkingRequested", scope, "scopeHash", limits) VALUES (%s, %s, %s, %s, %s, \'queued\', \'claude\', \'low\', %s, \'h\', %s)',
            (run_id, project, user, json.dumps({"type": "compare", "values": ["S2.105", "A3.01"]}),
             json.dumps(list(checks)), json.dumps(scope), json.dumps(limits) if limits else None),
        )
    return {"project": project, "run": run_id, "scope": scope, "user": user}


class FakeModel:
    """Answers each stage from the prompt it was actually sent, citing evidence
    ids it finds there — plus one it invents, which the job must drop."""

    def __init__(self, keep_question: str | None = None, fail_stage: str | None = None, on_call=None,
                 busy: dict | None = None):
        self.calls: list[dict] = []
        # {stage: n}: the first n calls of that stage fail, like a provider 503.
        self.busy = dict(busy or {})
        self.keep_question = keep_question or (
            "S2.105 shows column C-6 at this crossing and A3.01 shows no column there. Which is correct?"
        )
        self.fail_stage = fail_stage
        self.on_call = on_call

    def __call__(self, system, user, **kw):
        import llm

        stage = "discovery" if "DISCOVERY" in system else "reasoning" if "REASONING" in system else "verification"
        self.calls.append({"stage": stage, "user": user, **kw})
        if self.on_call:
            self.on_call(stage)
        if stage == self.fail_stage:
            return None
        if self.busy.get(stage, 0) > 0:
            self.busy[stage] -= 1
            return None
        if stage == "discovery":
            s = re.search(r'<evidence id="(ev\d+)" kind="text" sheet="S2.105"', user).group(1)
            a = re.search(r'<evidence id="(ev\d+)" kind="text" sheet="A3.01"', user).group(1)
            crop = re.search(r'<evidence id="(ev\d+)" kind="crop" sheet="S2.105"', user).group(1)
            body = {"observations": [
                {"checkId": "C01", "element": "column C-6", "location": "3/C",
                 "statement": "S2.105 shows column C-6 at this crossing", "evidenceIds": [s, crop]},
                {"checkId": "C01", "element": "column", "location": "3/C",
                 "statement": "A3.01 shows no column at this crossing", "evidenceIds": [a]},
                {"checkId": "C01", "statement": "invented", "evidenceIds": ["ev999"]},
            ]}
            self.ids = (s, a, crop)
        elif stage == "reasoning":
            s, a, crop = self.ids
            body = {"candidates": [
                {"checkId": "C01", "kind": "conflict", "element": "column C-6", "location": "3/C",
                 "issue": "column shown on one sheet only", "whyClarificationRequired": "the sheets disagree",
                 "evidenceIds": [s, crop, a]},
                {"checkId": "C01", "kind": "conflict", "element": "column", "location": "",
                 "issue": "one page only", "evidenceIds": [s]},
            ]}
        else:
            body = {"decisions": [
                {"index": 0, "decision": "keep", "subject": "Column C-6 on S2.105 but not A3.01",
                 "question": self.keep_question, "why": "the plans disagree", "priority": "high",
                 "confidence": "medium"},
                {"index": 1, "decision": "keep", "subject": "One sheet", "question": "Is it right?"},
            ]}
        return llm.Reply(text=json.dumps(body), stop_reason="end_turn", model="stub-model", input_tokens=100,
                         output_tokens=50, thinking="effort=low")


def _row(db, run_id):
    with db.connect() as conn:
        return conn.execute(
            'SELECT status::text, stage, error, usage, notes, "thinkingSent", "heartbeatAt" FROM rfi_review_runs WHERE id = %s',
            (run_id,),
        ).fetchone()


def _candidates(db, project):
    with db.connect() as conn:
        return conn.execute(
            'SELECT "checkType", origin, "reviewRunId", subject, question, "questionSource", evidence, priority, '
            'reasoning, status::text, fingerprint FROM rfi_candidates WHERE "projectId" = %s ORDER BY "checkType"',
            (project,),
        ).fetchall()


@needs_db
def test_a_review_saves_verified_candidates_and_reports_into_its_row(database, monkeypatch):
    import llm

    seeded = _seed(database)
    model = FakeModel()
    monkeypatch.setattr(llm, "complete", model)
    result = rfi_review.run(seeded["run"])

    assert [c["stage"] for c in model.calls] == ["discovery", "reasoning", "verification"]
    discovery = model.calls[0]
    # Two visual pages: an overview and one crop each, every image labelled.
    assert len(discovery["images"]) == 4 and len(discovery["image_labels"]) == 4
    # Whole sheets come first, in page order, so the prompt cache can reuse them.
    assert discovery["image_labels"][0] == "Whole sheet 1 of 2: S2.105"
    assert discovery["thinking"] == "low" and discovery["claude_model"] == rfi_review.REVIEW_MODEL
    assert model.calls[1]["images"] is None  # reasoning is text only

    status, stage, error, usage, notes, sent, beat = _row(database, seeded["run"])
    assert (status, error) == ("ready", None) and beat is not None
    assert usage["stages"]["discovery"]["calls"] == 1 and usage["total"]["calls"] == 3
    assert usage["total"]["inputTokens"] == 300 and sent == ["effort=low"]
    assert any("1 observation(s) dropped" in n for n in notes)
    assert any("two sources" in n for n in notes)  # the one-page conflict, rejected by the code

    with database.connect() as conn:
        results, manifest, coverage = conn.execute(
            'SELECT "checkResults", "evidenceManifest", coverage FROM rfi_review_runs WHERE id = %s', (seeded["run"],)
        ).fetchone()
        tagged = conn.execute(
            'SELECT stage, attempt FROM usage_events WHERE "reviewRunId" = %s ORDER BY "createdAt"', (seeded["run"],)
        ).fetchall()
    # Every question in the catalogue has an outcome; the unselected say so.
    from generated import RFI_REVIEW_CHECKS
    assert set(results) == {c["id"] for c in RFI_REVIEW_CHECKS} and results["C01"]["outcome"] == "candidate_found"
    assert results["G01"]["outcome"] == "candidate_found" and results["F04"]["outcome"] == "not_selected"
    # Every id the server issued is in the manifest, and each picture was kept.
    assert {m["evidenceId"] for m in manifest} >= set(re.findall(r'id="(ev\d+)"', discovery["user"]))
    pictures = [m for m in manifest if m["kind"] in ("page", "crop")]
    assert pictures and all(m["imageKey"] in database.stored_images for m in pictures)
    assert coverage["omissions"] == []
    # The ledger knows which run and stage paid for each call.
    assert [t[0] for t in tagged] == ["discovery", "reasoning", "verification"] or tagged == []

    rows = _candidates(database, seeded["project"])
    by_check = {r[0]: r for r in rows}
    review = by_check["C01"]
    assert review[1:3] == ("targeted_review", seeded["run"])
    assert review[5] == "model" and review[7] == "high"
    pages = {(e["pageNumber"], e["kind"]) for e in review[6]}
    assert pages == {(1, "text"), (1, "crop"), (2, "text")}
    assert all(e["sourceTrust"] for e in review[6])
    # G01 ran the scan's exact grid comparison on these two sheets.
    assert result["gridFindings"] >= 1
    grid = by_check["grid_mismatch"]
    assert grid[1:3] == ("targeted_review", seeded["run"]) and grid[5] == "template"


@needs_db
def test_a_rerun_keeps_a_dismissed_finding_dismissed(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    monkeypatch.setattr(llm, "complete", FakeModel())
    rfi_review.run(seeded["run"])
    with database.connect() as conn:
        conn.execute("UPDATE rfi_candidates SET status = 'dismissed' WHERE \"projectId\" = %s", (seeded["project"],))
        again = str(uuid.uuid4())
        conn.execute(
            # createdById too: without it the access re-check cancels the run
            # before it saves anything, and this test passed without a re-run.
            'INSERT INTO rfi_review_runs (id, "projectId", "createdById", target, "checkIds", status, scope, "scopeHash") '
            "SELECT %s, \"projectId\", \"createdById\", target, \"checkIds\", 'queued', scope, 'h' FROM rfi_review_runs WHERE id = %s",
            (again, seeded["run"]),
        )
    monkeypatch.setattr(llm, "complete", FakeModel(keep_question="S2.105 and A3.01 disagree about C-6. Which is correct?"))
    assert rfi_review.run(again).get("cancelled") is None
    rows = _candidates(database, seeded["project"])
    assert len(rows) == 1
    assert rows[0][9] == "dismissed" and rows[0][2] == seeded["run"]
    # The second run found the problem again. It must say where the existing
    # finding is, not read as "no problems" because it added nothing.
    with database.connect() as conn:
        results, notes = conn.execute(
            'SELECT "checkResults", notes FROM rfi_review_runs WHERE id = %s', (again,)
        ).fetchone()
    assert results["C01"]["outcome"] == "candidate_found" and results["C01"]["candidates"] == 0
    assert "dismissed earlier" in results["C01"]["reason"]
    assert any("Found again" in n and "dismissed earlier" in n for n in notes)


@needs_db
def test_an_ungrounded_question_is_rejected_not_saved(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    monkeypatch.setattr(llm, "complete", FakeModel(keep_question="Should C-6 be a W14x90 at 3/C?"))
    rfi_review.run(seeded["run"])
    assert _candidates(database, seeded["project"]) == []
    assert any("W14" in n or "90" in n for n in _row(database, seeded["run"])[4])


@needs_db
def test_a_failed_call_fails_the_run_and_saves_nothing(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    monkeypatch.setattr(llm, "complete", FakeModel(fail_stage="reasoning"))
    result = rfi_review.run(seeded["run"])
    status, stage, error, *_ = _row(database, seeded["run"])
    assert (status, stage) == ("failed", "reasoning") and "failed 3 times" in error
    assert result["stage"] == "reasoning"
    assert _candidates(database, seeded["project"]) == []


@needs_db
def test_a_cancel_between_stages_stops_the_run(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))

    def cancel(stage):
        if stage == "discovery":
            with database.connect() as conn:
                conn.execute("UPDATE rfi_review_runs SET status = 'cancelled' WHERE id = %s", (seeded["run"],))

    model = FakeModel(on_call=cancel)
    monkeypatch.setattr(llm, "complete", model)
    assert rfi_review.run(seeded["run"]) == {"cancelled": True}
    assert [c["stage"] for c in model.calls] == ["discovery"]
    assert _row(database, seeded["run"])[0] == "cancelled"


@needs_db
def test_a_scope_whose_evidence_was_reprocessed_goes_stale_before_any_call(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C01",))
    with database.connect() as conn:
        conn.execute("DELETE FROM chunks WHERE id = %s", (seeded["scope"]["chunks"][0]["chunkId"],))
    model = FakeModel()
    monkeypatch.setattr(llm, "complete", model)
    assert "stale" in rfi_review.run(seeded["run"])
    assert model.calls == []
    status, _, error, *_ = _row(database, seeded["run"])
    assert status == "stale" and "re-processed" in error


@needs_db
def test_a_busy_provider_is_asked_again_instead_of_failing_the_run(database, monkeypatch):
    """A Gemini 503 "high demand" on the reasoning call failed a whole review
    and threw away the discovery call already paid for."""
    import llm

    seeded = _seed(database, checks=("C01",))
    model = FakeModel(busy={"reasoning": 2})
    monkeypatch.setattr(llm, "complete", model)
    rfi_review.run(seeded["run"])
    status, _, error, usage, *_ = _row(database, seeded["run"])
    assert (status, error) == ("ready", None)
    assert [c["stage"] for c in model.calls] == ["discovery", "reasoning", "reasoning", "reasoning", "verification"]
    assert usage["stages"]["reasoning"]["failedCalls"] == 2 and usage["stages"]["reasoning"]["calls"] == 1


# --- C03: occurrences measured before an offset is called missing ----------------


class ColumnClaimModel:
    """Makes the claim the first real forming-plan review made: ONE missing-
    offset RFI over several column marks, cited to a close-up and the C03
    aid. What the job does with it is the test; the stub says nothing about
    what a real model would claim."""

    def __init__(self, marks: str):
        self.marks = marks
        self.calls: list[dict] = []

    def __call__(self, system, user, **kw):
        import llm

        stage = "discovery" if "DISCOVERY" in system else "reasoning" if "REASONING" in system else "verification"
        self.calls.append({"stage": stage, "user": user, **kw})
        if stage == "discovery":
            crop = re.search(r'<evidence id="(ev\d+)" kind="crop" sheet="S2.105"', user).group(1)
            aid = re.search(r'<evidence id="(ev\d+)" kind="aid" sheet="S2.105"', user).group(1)
            self.ids = [crop, aid]
            body = {"observations": [{"checkId": "C03", "element": f"columns {self.marks}", "location": "level 5",
                                      "statement": f"no offset dimension is shown beside {self.marks}",
                                      "evidenceIds": self.ids}]}
        elif stage == "reasoning":
            body = {"candidates": [{"checkId": "C03", "kind": "missing", "element": f"columns {self.marks}",
                                    "location": "level 5 forming plan", "issue": "no offset dimension from grid",
                                    "impact": "columns could be cast in the wrong place, a structural risk",
                                    "evidenceIds": self.ids}]}
        else:
            body = {"decisions": [{"index": 0, "decision": "keep", "subject": f"Missing grid offsets for {self.marks}",
                                   "question": f"Please provide offsets from grid for {self.marks}.",
                                   "why": "no dimension is shown", "priority": "high", "confidence": "high"}]}
        return llm.Reply(text=json.dumps(body), stop_reason="end_turn", model="stub-model", input_tokens=100,
                         output_tokens=50, thinking="effort=low")


@needs_db
def test_a_grouped_column_claim_is_narrowed_to_the_occurrences_that_are_off_grid(database, monkeypatch):
    """C-12 (D/4.7) and C-17 (B1.6/4.6) stand on their crossings: removed.
    C-8 (C.1/5) and C-16 (E/5) stand off grid line 5: kept, each clouded at
    its own column. The question is rebuilt from the measured occurrences."""
    import llm

    seeded = _seed(database, checks=("C03",))
    model = ColumnClaimModel("C-8, C-12, C-16, C-17")
    monkeypatch.setattr(llm, "complete", model)
    rfi_review.run(seeded["run"])
    assert [c["stage"] for c in model.calls] == ["discovery", "reasoning", "verification"]
    rows = _candidates(database, seeded["project"])
    assert len(rows) == 1
    check, _, _, subject, question, source, evidence, _, reasoning, *_ = rows[0]
    assert check == "C03" and source == "template"
    assert "C-8 near C.1/5" in question and "C-16 near E/5" in question
    assert "C-12" not in question and "C-17" not in question
    assert "Removed (centred on grid lines both ways): C-12 near D/4.7; C-17 near B1.6/4.6" in reasoning
    assert "structural risk" not in reasoning  # an inferred consequence is not appended
    findings = [e for e in evidence if e["role"] == "finding"]
    assert sorted(e["occurrence"]["occurrence"] for e in findings) == ["C-16@E/5", "C-8@C.1/5"]
    page = fitz.open(CLIENT_PDF)[0]
    for e in findings:
        box = fitz.Rect(e["bbox"]["x"], e["bbox"]["y"], e["bbox"]["x"] + e["bbox"]["width"], e["bbox"]["y"] + e["bbox"]["height"])
        assert e["occurrence"]["mark"] in {w[4] for w in page.get_text("words", clip=box)}
        assert box.width * box.height < 0.005 * page.rect.width * page.rect.height
    # The picture the model looked at of this sheet is not a location.
    assert not [e for e in evidence if e["kind"] in ("page", "crop")]
    with database.connect() as conn:
        results, = conn.execute('SELECT "checkResults" FROM rfi_review_runs WHERE id = %s', (seeded["run"],)).fetchone()
    assert results["C03"]["outcome"] == "candidate_found"
    measured = {o["occurrence"]: o["status"] for o in results["C03"]["occurrences"]}
    assert measured["C-12@D/4.7"] == "located_by_grid" and measured["C-17@B1.6/4.6"] == "located_by_grid"


@needs_db
def test_a_claim_about_centred_columns_is_rejected_before_verification_is_paid_for(database, monkeypatch):
    import llm

    seeded = _seed(database, checks=("C03",))
    model = ColumnClaimModel("C-12, C-17")
    monkeypatch.setattr(llm, "complete", model)
    rfi_review.run(seeded["run"])
    assert [c["stage"] for c in model.calls] == ["discovery", "reasoning"]
    assert _candidates(database, seeded["project"]) == []
    status, _, _, _, notes, *_ = _row(database, seeded["run"])
    assert status == "ready"
    assert any("every occurrence it names is centred" in n for n in notes)
    with database.connect() as conn:
        results, = conn.execute('SELECT "checkResults" FROM rfi_review_runs WHERE id = %s', (seeded["run"],)).fetchone()
    # The sheet still has columns nobody located: the question is not "no issue".
    assert results["C03"]["outcome"] == "insufficient_evidence" and results["C03"]["gaps"]


# --- what the grid comparison looked at ------------------------------------------


def _page(pid: str, sheet: str, discipline: str | None):
    from rfi_checks import Page

    return Page(pid, "d", 1, 1, sheet, None, discipline)


def _system(pid: str):
    from rfi_grid import GridSystem

    return GridSystem(pid, "red 27", {"1": 0.0, "2": 100.0, "3": 200.0}, {"A": 0.0, "B": 100.0, "C": 200.0}, {})


def test_two_sheets_of_one_discipline_say_nothing_was_compared():
    """Run 4 of a real review: two structural sheets, "0 disagreements", and
    no way to tell that from a clean comparison."""
    pages = [_page("a", "S2.105", "structural"), _page("b", "S2.106", "structural")]
    note = rfi_review.grid_scope_note(pages, [_system("a"), _system("b")], 0, [])
    assert "Nothing was compared" in note and "Compare sheets" in note
    assert "S2.105 (structural)" in note and "S2.106 (structural)" in note


def test_sheets_of_two_disciplines_name_the_pair_compared():
    pages = [_page("a", "S2.105", "structural"), _page("b", "A3.01", "architectural")]
    note = rfi_review.grid_scope_note(pages, [_system("a"), _system("b")], 1, [])
    assert "Compared: S2.105 with A3.01" in note and "Nothing was compared" not in note


def test_pages_without_a_grid_are_named():
    pages = [_page("a", "S2.105", "structural"), _page("b", "S6.01", "structural")]
    note = rfi_review.grid_scope_note(pages, [_system("a")], 0, [])
    assert "No grid bubbles read on S6.01" in note
    none = rfi_review.grid_scope_note(pages, [], 0, ["Grid check found no grid bubbles on any sheet"])
    assert none.count("grid bubbles") == 1 and "nothing was compared" in none


# --- the column overlay, through the job ---------------------------------------------


@pytest.mark.skipif(not TEST_DB, reason="set RFI_TEST_DATABASE_URL to a migrated database")
def test_a_review_lays_an_enlarged_plan_over_its_overall_plan(database, monkeypatch):
    """RFI 015's shape, drawn: an enlarged plan (1/4") with one column the
    overall plan (1/8") does not show. C01's exact half must save it without
    any model involvement, and the model must be shown the SAME area of both
    sheets as labelled pairs."""
    import llm
    import storage

    import test_plan_match as drawn

    doc = drawn.build(drawn.COLUMNS + [(36, 20, 2, 2)])
    monkeypatch.setattr(storage, "download_to_file", lambda key, path: doc.save(path))
    project, document, run_id = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    scope = {"sides": [], "pages": [], "chunks": []}
    user = str(uuid.uuid4())
    with database.connect() as conn:
        conn.execute(
            "INSERT INTO users (id, email, name, \"passwordHash\") VALUES (%s, %s, 'overlay test', 'x')",
            (user, f"{user}@test.invalid"),
        )
        conn.execute('INSERT INTO projects (id, name, "ownerId") VALUES (%s, \'overlay test\', %s)', (project, user))
        conn.execute(
            'INSERT INTO documents (id, "projectId", filename, "spacesKey", pages, status) '
            "VALUES (%s, %s, 'exhibit.pdf', 'k', 2, 'completed')",
            (document, project),
        )
        for n, sheet in ((1, "A3.27"), (2, "A3.35")):
            page_id, chunk_id = str(uuid.uuid4()), str(uuid.uuid4())
            conn.execute(
                'INSERT INTO pages (id, "documentId", "pageNumber", "combinedPageNumber", "sheetNumber", discipline) '
                "VALUES (%s, %s, %s, %s, %s, 'architectural')",
                (page_id, document, n, n, sheet),
            )
            conn.execute(
                'INSERT INTO chunks (id, "pageId", text, bbox, "tokenCount", kind) '
                "VALUES (%s, %s, %s, '{\"x\": 300, \"y\": 990, \"width\": 200, \"height\": 12}', 5, 'text')",
                (chunk_id, page_id, f"CONCRETE EXHIBIT {sheet}"),
            )
            scope["sides"].append({"label": sheet, "pageIds": [page_id]})
            scope["pages"].append({"pageId": page_id, "documentId": document, "pageNumber": n,
                                   "combinedPageNumber": n, "sheetNumber": sheet, "discipline": "architectural",
                                   "role": f"side:{n - 1}", "visual": True, "crops": []})
            scope["chunks"].append({"chunkId": chunk_id, "pageId": page_id, "kind": "text",
                                    "text": f"CONCRETE EXHIBIT {sheet}", "bbox": None, "tokenCount": 5, "score": 0})
        conn.execute(
            'INSERT INTO rfi_review_runs (id, "projectId", "createdById", target, "checkIds", status, provider, "thinkingRequested", '
            'scope, "scopeHash") VALUES (%s, %s, %s, %s, %s, \'queued\', \'claude\', \'low\', %s, \'h\')',
            (run_id, project, user, json.dumps({"type": "compare", "values": ["A3.27", "A3.35"]}),
             json.dumps(["C01"]), json.dumps(scope)),
        )

    calls = []

    def quiet_model(system, user, **kw):
        calls.append(kw)
        body = {"observations": []} if "DISCOVERY" in system else {"candidates": []}
        return llm.Reply(text=json.dumps(body), stop_reason="end_turn", model="stub", input_tokens=10, output_tokens=5)

    monkeypatch.setattr(llm, "complete", quiet_model)
    result = rfi_review.run(run_id)

    assert result["columnFindings"] == 1
    labels = calls[0]["image_labels"]
    pairs = [label for label in labels if "Pair 1 of" in label]
    assert len(pairs) == 2
    assert "first half: A3.35 detail 1 (1/4\" = 1'-0\")" in pairs[0]
    assert "second half: the same area on A3.27 (1/8\" = 1'-0\")" in pairs[1]
    with database.connect() as conn:
        rows = conn.execute(
            'SELECT "checkType", origin, "questionSource", question, evidence FROM rfi_candidates WHERE "projectId" = %s',
            (project,),
        ).fetchall()
        notes = conn.execute('SELECT notes FROM rfi_review_runs WHERE id = %s', (run_id,)).fetchone()[0]
    assert [(r[0], r[1], r[2]) for r in rows] == [("column_mismatch", "targeted_review", "template")]
    assert "A3.35 shows a 2'-0\" x 2'-0\" column" in rows[0][3]
    assert {e["sheetNumber"] for e in rows[0][4]} == {"A3.35", "A3.27"}
    assert any("line up, 1 differ" in n for n in notes)


def test_a_question_the_plan_could_not_show_its_sheet_kind_is_never_no_issue():
    # rfiReviewPlanner records what it could not put in front of the review;
    # F04 with no schedule in view ends insufficient, and a drawing named by
    # title reaches reasoning without deciding any one question's outcome.
    planned = {"evidenceGaps": [
        {"checkId": "F04", "need": "schedule", "reason": "the project has no schedule sheet"},
        {"checkId": None, "need": "architectural slab dimensional control plan",
         "reason": "S2.102 refers to it; no sheet in this project carries that title"},
        "junk",
    ]}
    gaps = rfi_review.planned_gaps(planned)
    assert gaps == [
        {"checkId": "F04", "field": "schedule sheet", "reason": "the project has no schedule sheet", "source": "plan"},
        {"checkId": None, "field": "architectural slab dimensional control plan",
         "reason": "S2.102 refers to it; no sheet in this project carries that title", "source": "plan"},
    ]
    obs = [{"checkId": "F04", "evidenceIds": ["ev1"]}, {"checkId": "O01", "evidenceIds": ["ev1"]}]
    results = rfi_review.check_results(["F04", "O01"], ["F04", "O01"], {}, obs, gaps, [], {})
    assert results["F04"]["outcome"] == "insufficient_evidence"
    assert results["F04"]["gaps"] == ["schedule sheet: the project has no schedule sheet"]
    assert results["O01"]["outcome"] == "complete_no_issue"
    assert "source: plan" in rfi_review.reasoning_system(["O01"])


def test_verification_is_told_which_referenced_drawings_are_not_in_the_project():
    # RFI 006: verification rejected "openings with no sizes" because the notes
    # defer sizes to a slab control plan the plan had already found missing.
    planned = {"evidenceGaps": [
        {"checkId": None, "need": "architectural slab dimensional control plan",
         "reason": "S2.107 refers to it; no sheet in this project carries that title"},
        {"checkId": "O01", "need": "elevation", "reason": "no elevation sheet was found"},
    ]}
    block = rfi_review.not_in_project_block(planned)
    assert "architectural slab dimensional control plan: S2.107 refers to it" in block
    assert "elevation" not in block  # a sheet-kind gap is a question's gap, not a missing drawing
    assert rfi_review.not_in_project_block({}) == ""
    assert "<not_in_project>" in rfi_review.verification_system()


def test_grounded_accepts_a_printed_length_in_the_other_unit_and_nothing_looser():
    """18" where the sheet prints 1'-6" is the same fact; a stray digit is not —
    16" on the sheet must not ground "#4 bars at level 1"."""
    assert rfi_review.grounded('Detail 4 shows a 1\'-4" (16") slab vs 8".', 'SLAB 1\'-4" THICK vs 8"')[0]
    assert rfi_review.grounded('Column is 2\'-0" (24") square.', '24" X 24" COLUMN')[0]
    assert rfi_review.grounded('Footing is 18" deep.', 'FOOTING 1\'-6" DEEP')[0]
    assert not rfi_review.grounded('Detail 4 shows an 18" slab.', 'SLAB 1\'-4" THICK vs 8"')[0]
    assert not rfi_review.grounded("Provide #4 bars at level 1.", 'SLAB 16" THICK')[0]
    assert not rfi_review.grounded('Use 6 dowels.', 'PIER 36" DIA')[0]


def test_grid_strips_sit_inside_the_bubbles_densest_first_and_map_to_unrotated(monkeypatch):
    """Victaulic RFI 007: the grid strings that disagree run down A1.3's right
    edge, past its bottom string. Strips cover the band inside each row of
    bubbles, the densest first, returned in the page's UNROTATED space."""
    import fitz
    import grid

    def bubble(x, y):
        return [x - 12, y - 12, x + 12, y + 12]

    right = {f"R{i}": [bubble(2287, 430 + 120 * i)] for i in range(6)}  # six lines, 120pt apart
    bottom = {f"B{i}": [bubble(300 + 300 * i, 1409)] for i in range(6)}  # six lines, 300pt apart
    system = {"style": "black 24pt", "along_y": {k: v[0][1] + 12 for k, v in right.items()},
              "along_x": {k: v[0][0] + 12 for k, v in bottom.items()}, "bubbles": {**right, **bottom}}
    for rotation in (0, 90):
        doc = fitz.open()
        page = doc.new_page(width=2592, height=1728) if rotation == 0 else doc.new_page(width=1728, height=2592)
        page.set_rotation(rotation)
        monkeypatch.setattr(grid, "styled_systems", lambda _p: [system])
        got = rfi_review.grid_strip_regions(page, 3)
        shown = [fitz.Rect(r * page.rotation_matrix).normalize() for r in got]
        assert len(shown) == 3
        # The right row is denser, so its windows come first; each is inside the bubbles, reaching the strings.
        assert all(r.x1 <= 2300 and r.x0 < 2287 - 100 for r in shown[:2])
        assert shown[2].y1 <= 1422 and shown[2].y0 < 1409 - 100
        assert all(r.height <= rfi_review.GRID_STRIP_MAX_PT + 1 and r.width <= rfi_review.GRID_STRIP_MAX_PT + 1 for r in shown)
    monkeypatch.setattr(grid, "styled_systems", lambda _p: [])
    assert rfi_review.grid_strip_regions(page, 3) == []
    assert rfi_review.grid_strip_regions(page, 0) == []


def test_a_sheet_whose_labels_are_drawn_as_lines_still_gets_strips_from_its_rows_of_bubbles(monkeypatch):
    """Victaulic S1.1G: no text layer, so no grid can be read — but its bubbles
    are circles in a row, and the string that disagrees (13'-11 1/4") runs
    beside them. A lone circle, or circles of another size, make no row."""
    import fitz
    import grid

    doc = fitz.open()
    page = doc.new_page(width=2592, height=1728)
    shape = page.new_shape()
    for y in (226, 560, 750, 897, 1053, 1235):  # a right-hand row, each drawn as two half-circles + lines
        shape.draw_bezier((1756, y - 2), (1751, y - 23), (1725, y - 22), (1721, y - 2))
        shape.draw_line((1721, y - 2), (1721, y + 2))
        shape.draw_bezier((1721, y + 2), (1723, y + 22), (1751, y + 24), (1756, y + 4))
        shape.draw_line((1756, y + 4), (1756, y - 2))
        shape.finish(closePath=False)
    shape.draw_circle((300, 300), 9)  # a lone small circle: no row
    shape.finish()
    shape.commit()
    circles = grid.drawn_circles(page)
    assert len([c for c in circles if c.x0 > 1700]) == 6 and all(28 < c.width < 40 for c in circles if c.x0 > 1700)
    rows = grid.bubble_rows(circles)
    assert [(v, len(g)) for v, g in rows] == [(True, 6)]
    monkeypatch.setattr(grid, "styled_systems", lambda _p: [])
    strips = rfi_review.grid_strip_regions(page, 2)
    assert len(strips) == 2 and all(r.x1 <= 1757 and r.x0 < 1600 for r in strips)
    # Cut at bubbles: the 15 -> 15.6 string (y 560-750) lies whole inside one strip.
    assert any(r.y0 <= 560 and r.y1 >= 750 for r in strips)


def test_grid_spacings_go_into_the_inventory_one_span_per_sheet_and_code_compares_them():
    """Victaulic RFI 007: S1.1G prints 13'-11 1/4" for grid 15 to 15.6 where S1.1D
    prints 14'-0". Discovery read both and compared neither; recorded as one span
    per sheet, value_conflicts proposes the conflict."""
    assert "grid 15 to 15.6" in rfi_review.discovery_questions(["G01"])
    assert "Grid spacing" not in rfi_review.discovery_questions(["F01"])
    assert "Grid spacing" not in rfi_review.discovery_system()  # the shared opening never varies
    rows = [
        {"checkId": "G01", "entity": "grid 15 to 15.6", "location": "", "source": "S1.1G",
         "fields": [{"name": "spacing", "value": "13'-11 1/4\"", "state": "supported", "evidenceIds": ["ev51"], "derived": False}]},
        {"checkId": "G01", "entity": "grid 15 to 15.6", "location": "", "source": "S1.1D",
         "fields": [{"name": "spacing", "value": "14'-0\"", "state": "supported", "evidenceIds": ["ev55"], "derived": False}]},
        {"checkId": "G01", "entity": "grid 14 to 15", "location": "", "source": "S1.1G",
         "fields": [{"name": "spacing", "value": "25'-0\"", "state": "supported", "evidenceIds": ["ev51"], "derived": False}]},
        {"checkId": "G01", "entity": "grid 14 to 15", "location": "", "source": "S1.1D",
         "fields": [{"name": "spacing", "value": "25'-0\"", "state": "supported", "evidenceIds": ["ev55"], "derived": False}]},
    ]
    got = rfi_review.value_conflicts(rows)
    assert len(got) == 1 and got[0]["element"] == "grid 15 to 15.6"
    assert "13'-11 1/4" in got[0]["issue"] and "14'-0" in got[0]["issue"]


def test_grid_strips_are_read_again_for_every_span_and_the_closer_reading_wins():
    """Victaulic RFI 007: discovery recorded A1.3's and S1.1D's spans, which agree,
    and none of S1.1G's. One follow-up shown only the strips fills them in."""
    strip = ev("ev51", "crop", 45)
    strip.caption, strip.sheet_number = rfi_review.GRID_STRIP_CAPTION, "S1.1G"
    other = ev("ev9", "crop", 6)

    def span(entity, source, value, eid):
        return {"checkId": "G01", "entity": entity, "location": "", "source": source,
                "fields": [{"name": "spacing", "value": value, "state": "supported", "evidenceIds": [eid], "derived": False}]}

    first = [span("grid 15 to 15.6", "S1.1D", "14'-0\"", "ev9"), span("grid 15 to 15.6", "S1.1G", "14'-0\"", "ev9")]
    seen = {}

    def ask(user, shown):
        seen["shown"] = [e.id for e in shown]
        assert "grid_spans" in user
        return [span("grid 15 to 15.6", "S1.1G", "13'-11 1/4\"", "ev51"), span("Grid 14 to 15", "s1.1g", "25'-0\"", "ev51"),
                span("column C-6", "S1.1G", "14 x 30", "ev51")]

    got, note = rfi_review.complete_grid_spans(first, [strip, other], ask)
    assert seen["shown"] == ["ev51"]  # only the strips
    by = {(r["entity"].lower(), r["source"].upper()): r["fields"][0]["value"] for r in got}
    assert by[("grid 15 to 15.6", "S1.1G")] == "13'-11 1/4\"" and by[("grid 15 to 15.6", "S1.1D")] == "14'-0\""
    assert ("grid 14 to 15", "S1.1G") in by and not any(e.startswith("column") for e, _ in by)
    assert "S1.1G" in note and "1 added, 1 re-read" in note
    assert len(rfi_review.value_conflicts(got)) == 1
    # No strips: nothing asked. A failed call keeps what discovery had.
    assert rfi_review.complete_grid_spans(first, [other], ask) == (first, None)

    def fails(user, shown):
        raise rfi_review.StageFailed("discovery", "boom")

    kept, why = rfi_review.complete_grid_spans(first, [strip], fails)
    assert kept == first and "not read again" in why


def test_evidence_text_is_shown_with_plain_words_and_printed_marks():
    """Capitals cost tokens (1.42 characters a token on a real request), so a
    text piece is SHOWN with its ordinary words in lower case — and every mark,
    sheet number, grid name, size and dimension exactly as the drawing prints
    it. The stored text, which quotes and the wording guard read, is untouched."""
    printed = ("PIER CAP AT EXTERIOR COLUMN\nT.O.C. SEE PLAN\nP30-30 (-26'-2\")\nHSS8X8X3/8 TYP.\n"
               "SEE 24/S4.02 AT GRID BA/B7\nRTU-3 80 MBH\nPC4 W/ (8) #8 VERT\nSLAB-ON-GRADE\nCMU WALL AT A-301")
    shown = rfi_review.plain_case(printed)
    assert shown == ("pier cap AT exterior column\nT.O.C. see plan\nP30-30 (-26'-2\")\nHSS8X8X3/8 TYP.\n"
                     "see 24/S4.02 AT grid BA/B7\nRTU-3 80 mbh\nPC4 W/ (8) #8 vert\nslab-ON-grade\ncmu wall AT A-301")
    # Every identifier the checks know, and every digit, survives unchanged.
    assert rfi_review.rfi_scan._IDENT.findall(shown) == rfi_review.rfi_scan._IDENT.findall(printed)
    assert re.findall(r"\d+", shown) == re.findall(r"\d+", printed)
    piece = ev("ev1", text=printed)
    block = rfi_review._evidence_block(piece)
    assert "pier cap AT exterior column" in block and piece.text == printed
    # A question quoting the drawing in capitals is grounded in the stored text.
    assert rfi_review.grounded("What is the T.O.C. at pier cap P30-30 (SEE PLAN)?", piece.text)[0]
    # Server-written evidence (aids, grid readings) is sent as written.
    assert "MEASURED: C-6" in rfi_review._evidence_block(ev("ev2", kind="aid", text="MEASURED: C-6 is 2 ft off grid BA"))


def test_batch_mode_sends_the_same_call_as_one_batch_entry(monkeypatch):
    """`limits.useBatch` (the plan's "half price, slower" choice) changes HOW a
    call is sent, never what is asked: same system, prompt, pictures, labels and
    thinking — and the reply comes back whole, priced under the batch name."""
    usage = rfi_review.ReviewUsage(provider="claude", model="claude-sonnet-5-5", thinking="low")
    run = {"id": "r", "projectId": "p", "limits": {"useBatch": True, "thinkingEffort": "low"}}
    picture = ev("ev9", kind="crop")
    picture.image = b"png"
    seen = {}

    def batch(prompts, *, replies, **kw):
        seen.update(kw, prompts=prompts)
        replies["call"] = rfi_review.llm.Reply(text="{}", stop_reason="end_turn", model="claude-sonnet-5-5-batch", input_tokens=7)
        return {"call": "{}"}

    monkeypatch.setattr(rfi_review.llm, "complete_batch", batch)
    monkeypatch.setattr(rfi_review.llm, "complete", lambda *a, **k: pytest.fail("batch mode made a direct call"))
    reply = rfi_review._send("SYSTEM", "PROMPT", run=run, usage=usage, budget=900, images=[picture])
    assert reply.model == "claude-sonnet-5-5-batch" and reply.input_tokens == 7
    assert seen["prompts"] == {"call": "PROMPT"} and seen["system"] == "SYSTEM" and seen["max_tokens"] == 900
    assert seen["images"] == {"call": [b"png"]} and seen["image_labels"] == {"call": [picture.label()]}
    assert seen["claude_model"] == "claude-sonnet-5-5" and seen["json_only"] is True

    # Without the choice, the call is direct, as it always was.
    direct = {}
    monkeypatch.setattr(rfi_review.llm, "complete", lambda system, prompt, **k: direct.update(k, system=system) or "REPLY")
    monkeypatch.setattr(rfi_review.llm, "complete_batch", lambda *a, **k: pytest.fail("a direct run used a batch"))
    run["limits"] = {"thinkingEffort": "low"}
    assert rfi_review._send("SYSTEM", "PROMPT", run=run, usage=usage, budget=900, images=[picture]) == "REPLY"
    assert direct["images"] == [b"png"] and direct["system"] == "SYSTEM"


def _broken_then(monkeypatch, fix_text):
    """_send stub: the stage call returns a reply no local repair can parse; the
    repair call (no pictures, thinking off) returns `fix_text`; a third call is
    the old whole-stage retry."""
    calls = []
    broken = '{"observations": [{"checkId": "G01", "statement": "grid "C.1" has no dimension"} {"checkId": "G01"}]}'

    def send(system, prompt, *, images, thinking=None, **kw):
        calls.append({"system": system, "images": images, "thinking": thinking, "prompt": prompt})
        if len(calls) == 1:
            return rfi_review.llm.Reply(text=broken, stop_reason="end_turn", input_tokens=68000, output_tokens=4000)
        if system == rfi_review.FIX_JSON_SYSTEM:
            return rfi_review.llm.Reply(text=fix_text, stop_reason="end_turn", input_tokens=4000, output_tokens=4000)
        return rfi_review.llm.Reply(text='{"observations": []}', stop_reason="end_turn", input_tokens=68000)

    monkeypatch.setattr(rfi_review, "_send", send)
    monkeypatch.setattr(rfi_review, "_stage_calls", lambda *a: None, raising=False)
    monkeypatch.setattr(rfi_review, "_status", lambda run_id: "running")
    return calls, broken


def test_a_cancelled_review_pays_for_no_further_call(monkeypatch):
    # Discovery's follow-up went out after the person pressed Cancel: only checkpoints and retries looked.
    calls, _ = _broken_then(monkeypatch, "")
    monkeypatch.setattr(rfi_review, "_status", lambda run_id: "cancelled")
    usage = rfi_review.ReviewUsage(provider="claude", model="claude-sonnet-5-5", thinking="medium")
    with pytest.raises(rfi_review.Cancelled):
        rfi_review._ask("discovery", "SYS", "USER", rfi_review.parse_json_object,
                        run={"id": "run1", "projectId": "p", "limits": {}}, usage=usage)
    assert calls == []


def test_a_broken_reply_is_repaired_from_the_reply_alone_not_by_resending_the_drawings(monkeypatch):
    # UT Law grid review, 25 Nov: one discovery reply broke as JSON and the retry re-sent
    # ~68k tokens of drawings (~$0.08) to fix its punctuation.
    fixed = '{"observations": [{"checkId": "G01", "statement": "grid \\"C.1\\" has no dimension"}, {"checkId": "G01"}]}'
    calls, broken = _broken_then(monkeypatch, fixed)
    assert rfi_review.parse_json_object(broken) is None
    usage = rfi_review.ReviewUsage(provider="claude", model="claude-sonnet-5-5", thinking="medium")
    run = {"id": "run1", "projectId": "p", "limits": {}}
    picture = ev("ev9", kind="crop")
    picture.image = b"png"
    out = rfi_review._ask("discovery", "SYS", "USER", rfi_review.parse_json_object, run=run, usage=usage, images=[picture])
    assert out["observations"][0]["statement"] == 'grid "C.1" has no dimension'
    assert len(calls) == 2
    assert calls[1]["images"] == [] and calls[1]["thinking"] == "off" and calls[1]["prompt"] == broken
    assert usage.stage("discovery").input_tokens == 72000


def test_a_repair_that_changes_the_words_is_refused_and_the_stage_asked_again(monkeypatch):
    reworded = '{"observations": [{"checkId": "G01", "statement": "grid C.1 is missing a locating dimension"}]}'
    calls, _ = _broken_then(monkeypatch, reworded)
    usage = rfi_review.ReviewUsage(provider="claude", model="claude-sonnet-5-5", thinking="medium")
    out = rfi_review._ask("discovery", "SYS", "USER", rfi_review.parse_json_object,
                          run={"id": "run1", "projectId": "p", "limits": {}}, usage=usage)
    assert out == {"observations": []} and len(calls) == 3
    assert calls[2]["system"] == "SYS" and "ONLY the JSON" in calls[2]["prompt"]


def test_same_content_refuses_dropped_items():
    raw = '{"a": ["one", "two", "three"] "b": "x"}'
    assert rfi_review._same_content(raw, {"a": ["one", "two", "three"], "b": "x"})
    assert not rfi_review._same_content(raw, {"a": ["one"], "b": "x"})


# --- a conflict must quote lengths its sheets print --------------------------

def _ev(i, doc, page, sheet, kind="page"):
    return rfi_review.Evidence(id=f"ev{i}", kind=kind, document_id=doc, page_number=page, combined_page_number=None,
                               sheet_number=sheet, side=None, bbox=None)


_DENVER_EV = {"ev1": _ev(1, "s", 11, "S-101A"), "ev2": _ev(2, "a", 10, "A-101")}
_DENVER_WORDS = {("s", 11): "10' - 3\" 24' - 0\" 22' - 6\" 26' - 6\" 175' - 6\"",
                 ("a", 10): "10' - 3\" 24' - 0\" 22' - 6\" 26' - 6\" 175' - 6\""}
_DENVER_Q = {"subject": "Grid 5-4 bay: 26'-6\" on S-101A vs 26'-0\" on A-101",
             "question": "Is the grid 5 to 4 bay 26'-6\" as printed on S-101A, or 26'-0\" as printed on A-101?"}


def test_a_conflict_quoting_a_length_no_cited_sheet_prints_is_rejected():
    """Denver PD: A-101's picture read as 26'-0"; A-101's own text prints 26'-6"."""
    cand = {"kind": "conflict", "evidenceIds": ["ev1", "ev2"]}
    why = rfi_review.unprinted_lengths(cand, _DENVER_Q, _DENVER_EV, _DENVER_WORDS, set())
    assert why and "26'-0\"" in why and "26'-6" not in why


@pytest.mark.parametrize("change", [
    "printed",        # the value really is on a cited sheet
    "bare",           # printed without the inch mark (OCR lines)
    "missing_kind",   # not a conflict: a missing value may be derived
    "drawn",          # a sheet drawn as lines has no words to check against
    "no_words",       # a cited page whose words could not be read
])
def test_a_conflict_is_kept_when_the_rule_cannot_tell(change):
    cand = {"kind": "conflict", "evidenceIds": ["ev1", "ev2"]}
    words, drawn = dict(_DENVER_WORDS), set()
    if change == "printed":
        words[("a", 10)] += " 26' - 0\""
    elif change == "bare":
        words[("a", 10)] += " 26'-0"
    elif change == "missing_kind":
        cand["kind"] = "missing"
    elif change == "drawn":
        drawn = {"A-101"}
    elif change == "no_words":
        del words[("a", 10)]
    assert rfi_review.unprinted_lengths(cand, _DENVER_Q, _DENVER_EV, words, drawn) is None


def test_an_inch_value_printed_as_a_bare_number_is_not_ruled_out():
    cand = {"kind": "conflict", "evidenceIds": ["ev1", "ev2"]}
    q = {"subject": "Slab 8\" vs 1'-4\"", "question": "Is the pit slab 8\" or 1'-4\"?"}
    words = {("s", 11): "PIT SLAB 8 THICK", ("a", 10): "1'-4\""}
    assert rfi_review.unprinted_lengths(cand, q, _DENVER_EV, words, set()) is None
    words[("s", 11)] = "PIT SLAB THICK"
    assert "8\"" in rfi_review.unprinted_lengths(cand, q, _DENVER_EV, words, set())


# --- a finding must name marks its sheets print -------------------------------

_PARKS_EV = {"ev1": _ev(1, "s", 3, "S100")}
_PARKS_WORDS = {("s", 3): "FOOTING SCHEDULE W1.5 W2.0 W4.0 F4.0 SEE S501"}
_PARKS_Q = {"subject": "W4.2 footing mark on S100 has no entry in the footing schedule",
            "question": "Footing mark W4.2 on S100 is not in the schedule. What are its size and reinforcing?"}


def test_a_mark_none_of_its_sheets_prints_is_rejected():
    """9782 Parks: W4.2 read off S100's picture; its text and OCR print W1.5, W2.0, W4.0."""
    why = rfi_review.unprinted_marks({"kind": "missing", "evidenceIds": ["ev1"]}, _PARKS_Q, _PARKS_EV,
                                     _PARKS_WORDS, set())
    assert why and "W4.2" in why and "S100" not in why.split("(")[0]


@pytest.mark.parametrize("change", [
    "printed",      # the mark really is on the sheet
    "family",       # the sheet prints fewer than two other marks of the family: not readable as text there
    "sheet",        # a sheet number of the project is never a mark
    "drawn",        # a sheet drawn as lines can only be read off its picture
    "no_words",     # a cited page whose words could not be read
    "searched",     # printed on a sheet a search found for this finding
])
def test_a_mark_is_kept_when_the_rule_cannot_tell(change):
    cand = {"kind": "missing", "evidenceIds": ["ev1"]}
    ev, words, drawn, q, sheets = dict(_PARKS_EV), dict(_PARKS_WORDS), set(), dict(_PARKS_Q), frozenset()
    if change == "printed":
        words[("s", 3)] += " W4.2"
    elif change == "family":
        words[("s", 3)] = "FOOTING SCHEDULE W1.5 F4.0"
    elif change == "sheet":
        q["question"] = "See W4.2 detail."
        words[("s", 3)] += " W4.2"
        q["subject"] = "Footing W4.0 refers to W9.1"
        sheets = frozenset({"W91"})
    elif change == "drawn":
        drawn = {"S100"}
    elif change == "no_words":
        words = {}
    elif change == "searched":
        ev["ev2"] = _ev(2, "s", 9, "S501")
        words[("s", 9)] = "W4.2 2'-0\" WIDE"
        cand["searched"] = ["ev2"]
    assert rfi_review.unprinted_marks(cand, q, ev, words, drawn, sheets) is None
