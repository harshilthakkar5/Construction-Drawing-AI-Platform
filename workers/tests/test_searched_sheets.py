"""What a review finds when it searches the project for the sheet that answers a problem."""
import os
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import rfi_review  # noqa: E402
from test_rfi_review import database  # noqa: E402,F401

needs_db = pytest.mark.skipif(not os.environ.get("RFI_TEST_DATABASE_URL"), reason="set RFI_TEST_DATABASE_URL to a migrated database")
RARE = {"fire": 2.0, "rate": 2.0, "hatch": 3.0, "floor": 0.5}


def test_the_text_holding_more_of_the_search_beats_the_one_repeating_a_word():
    wanted = {"fire": 1, "rate": 2, "hatch": 3}
    note = rfi_review.search_score(wanted, {"fire": [1, 9, 20], "rate": [2, 10, 21]}, RARE)
    hatch = rfi_review.search_score(wanted, {"rate": [5], "hatch": [7]}, RARE)
    assert hatch > note - 2.0 and rfi_review.near_words(wanted, {"rate": [5], "hatch": [7]}) == [("rate", "hatch")]
    assert rfi_review.search_score({"floor": 1, "hatch": 2}, {"floor": [1], "hatch": [3]}, RARE) \
        > rfi_review.search_score({"floor": 1, "hatch": 2}, {"floor": [1], "hatch": [30]}, RARE)


@needs_db
def test_the_search_reads_the_named_sheet_and_the_sheet_that_answers(database):  # noqa: F811
    project = str(uuid.uuid4())
    sheets = [
        ("S-132", "structural", "FIRE-RATED HATCH PER ARCH DRAWINGS. SIZE PER ARCHITECTURAL DRAWINGS. ARCHITECTURAL DRAWINGS"),
        ("A-123", "architectural", "MECHANICAL ROOM 2 HR RATED ACCESS HATCH"),
        ("A-801", "architectural", "SEE ARCHITECTURAL DRAWINGS FOR SIZE AND DETAILS. SEE DRAWINGS"),
        ("A-101", "architectural", "WINDOW SILL HEIGHT WINDOW HEAD HEIGHT SEE A-603 WINDOW SCHEDULE"),
        ("A-603", "architectural", "WINDOW SCHEDULE W1 SILL 3'-0\""),
        ("A-111", "architectural", "ATC TOWER FLOOR PLAN"),
        ("S-133", "structural", "N6 6\" CONCRETE SLAB"),
        ("S-136", "structural", "A4 KEY PLAN KEY NOTES"),
        ("A-124", "architectural", "SLAB OPENING ABOVE"),
        ("S-134", "structural", "N6 4\" TOPPING"),
        ("S-135", "structural", "N6 CURB"),
        ("A-622", "architectural", "FIRE RATED GLAZING"),
        ("A-622", "architectural", "FIRE RATED DOORS OF THE ATC TOWER FLOOR"),
    ]
    with database.connect() as conn:
        conn.execute("INSERT INTO projects (id, name) VALUES (%s, 'searched')", (project,))
        doc = str(uuid.uuid4())
        conn.execute('INSERT INTO documents (id, "projectId", filename, "spacesKey", pages, status) '
                     "VALUES (%s, %s, 'x.pdf', 'k', 5, 'completed')", (doc, project))
        for n, (sheet, discipline, text) in enumerate(sheets, 1):
            page = str(uuid.uuid4())
            conn.execute('INSERT INTO pages (id, "documentId", "pageNumber", "combinedPageNumber", "sheetNumber", discipline, "fullyProcessed") '
                         "VALUES (%s, %s, %s, %s, %s, %s, true)", (page, doc, n, n, sheet, discipline))
            conn.execute('INSERT INTO chunks (id, "pageId", text, bbox, "tokenCount", kind) VALUES (%s, %s, %s, \'{}\', 5, \'text\')',
                         (str(uuid.uuid4()), page, text))
        conn.execute('INSERT INTO chunk_identifiers ("chunkId", identifier) SELECT c.id, i FROM chunks c JOIN pages p ON p.id = c."pageId", '
                     'unnest(cdip_identifiers(c.text)) i WHERE p."documentId" = %s ON CONFLICT DO NOTHING', (doc,))
    found = rfi_review.resolving_search(project, "fire-rated hatch size on architectural drawings", set())
    assert found[0]["sheetNumber"] == "A-123" and found[0]["phrase"] == ["hatch", "rate"]
    assert "A-801" not in [h["sheetNumber"] for h in found]  # only the words that say where to look
    named = rfi_review.resolving_search(project, "A-603 window schedule sill height", set())
    assert named[0]["sheetNumber"] == "A-603"
    assert rfi_review.resolving_search(project, "A-603 window schedule", {named[0]["chunkId"]})[0]["sheetNumber"] == "A-101"
    # The sheets it guesses never fill every place, and where it would look is not what it looks for.
    guess = rfi_review.resolving_search(project, "fire-rated hatch size (architectural ATC tower floor plans, A-111, A-622)", set())
    assert {"A-622", "A-123"} <= {h["sheetNumber"] for h in guess} and len(guess) == 4
    # A key note's tag is on other plans too, for other notes: it is one rare word, not the first place.
    tagged = rfi_review.resolving_search(project, "fire-rated hatch size, architectural plan A-111, N6", set())
    assert [h["sheetNumber"] for h in tagged].index("A-123") < 2
    # "key note" says where to look too, and "A4/A-603" names a detail, no mark A4.
    keyed = rfi_review.resolving_search(project, "fire-rated hatch size, key note N6; A4/A-603", set())
    assert "A-123" in [h["sheetNumber"] for h in keyed] and "S-136" not in [h["sheetNumber"] for h in keyed]
    # The problem's own note sends the reader to architectural: looked at first, though the search never says so.
    sent = rfi_review.resolving_search(project, "slab N6 opening", set(), left_to={"architectural"})
    assert sent and sent[0]["sheetNumber"].startswith("A-")
    # "SEE A-603" is no reason to read a sheet: only A-603's own pieces come first for its number.
    sill = rfi_review.resolving_search(project, "A-603 rated access hatch", set())
    assert [h["sheetNumber"] for h in sill][:1] == ["A-123"] and "A-101" not in [h["sheetNumber"] for h in sill]


def _page(rotation=0):
    page = fitz.open().new_page(width=1200, height=900)
    page.insert_text((900, 700), "2 HR RATED")
    page.insert_text((900, 712), "ACCESS HATCH")
    page.insert_text((60, 60), "HATCH PATTERN")
    page.set_rotation(rotation)
    return page


def test_the_window_is_round_the_words_printed_together_at_any_rotation():
    for rotation in (0, 90, 180, 270):
        page = _page(rotation)
        window = rfi_review.words_window(page, ["hatch", "rate"])
        back = fitz.Rect(window * page.derotation_matrix).normalize()
        assert back.contains(fitz.Point(920, 705)) and page.rect.contains(window)
        assert "RATED" in page.get_text("text", clip=back)
    assert rfi_review.words_window(_page(), ["hatch", "vault"]) is None


def test_one_close_up_a_sheet_and_none_where_the_review_already_looked(monkeypatch):
    @contextmanager
    def documents(project_id, ids):
        yield lambda doc, n: _page()

    monkeypatch.setattr(rfi_review, "_documents", documents)
    hit = lambda n, phrase: {"documentId": "d", "pageNumber": n, "phrase": phrase}  # noqa: E731
    hits = [hit(1, ["hatch", "rate"]), hit(1, ["hatch", "rate"]), hit(2, ["hatch", "rate"]), hit(3, []), hit(4, ["hatch", "rate"])]
    got = rfi_review.searched_closeups("p", hits, 2, {("d", 2)})
    assert [h["pageNumber"] for h in got] == [1, 4]
    assert got[0]["image"].startswith(b"\x89PNG") and got[0]["imageBox"]["width"] == 400
    assert rfi_review.searched_closeups("p", hits, 0) == []
    # The best match is looked at first, not the sheet the search guessed.
    ranked = [dict(hit(5, ["hatch", "rate"]), rank=1.0), dict(hit(6, ["hatch", "rate"]), rank=9.0)]
    assert [h["pageNumber"] for h in rfi_review.searched_closeups("p", ranked, 1)] == [6]


def test_a_value_left_to_drawings_nobody_uploaded_is_a_drawing_to_add_not_a_question():
    """Navy tower S-113's opening R10 was raised twice in a project with no mechanical sheet."""
    text = "R10 FLOOR OPENING. COORDINATE SIZE AND LOCATION OF OPENING WITH MECHANICAL"
    ev = {"ev1": rfi_review.Evidence(id="ev1", kind="text", document_id="d", page_number=1, combined_page_number=1,
                                     sheet_number="S-113", side=None, bbox=None, chunk_id="c", text=text + " SEE CIVIL")}
    both = {"structural", "architectural"}

    def left(issue, disciplines=both, kind="missing"):
        return rfi_review.left_to_missing_discipline({"kind": kind, "issue": issue, "evidenceIds": ["ev1"]}, ev, disciplines)

    # The three wordings real runs gave it.
    assert left("R10 requires a framed floor opening with size and location to be coordinated with mechanical drawings. "
                "No size or locating dimension is shown.") == "mechanical"
    assert left("S-113 key note R10 calls for a framed floor opening and defers its size and location to the mechanical "
                "drawings. The note prints no size.") == "mechanical"
    assert left("Opening R10 has no size. Its note says to coordinate size and location with the mechanical drawings.") == "mechanical"
    # Uploaded, or the disciplines unknown: an ordinary question.
    issue = "R10 defers its size to the mechanical drawings."
    assert left(issue, both | {"mechanical"}) is None and left(issue, both | {"hvac"}) is None and left(issue, set()) is None
    assert left(issue, kind="conflict") is None
    # One of the two sets IS here; another value is deferred inside this set; the note never says it.
    assert left("The size is coordinated with the architectural or mechanical drawings.") is None
    assert left("The wall T.O.C. reads SEE PLAN and the weir reads SEE CIVIL.") is None
    assert left("The size is deferred to the plumbing drawings.") is None
    # An "electrical vault" is a thing, not a set of drawings.
    assert left("Electrical vault roof slab thickness is deferred to plan in sections 3/S3010-1, but not given.") is None
    assert rfi_review.left_to_disciplines({"issue": "Note N6 is to be coordinated with architectural, but no size is shown."}) == {"architectural"}
    assert rfi_review.left_to_disciplines({"issue": "No size is shown.", "why": None}) == set()
