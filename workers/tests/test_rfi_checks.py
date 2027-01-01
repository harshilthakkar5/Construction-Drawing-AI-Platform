"""The RFI checks decide what is missing, so every guard that keeps a false
finding out is tested here as carefully as the finding itself.

The asymmetry these tests encode: a missed gap is found the normal way, by a
person reading the drawings. A false one becomes a question someone has to
answer, and ten of those and nobody opens the feature again. So most tests
below are "this must NOT be a finding".
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest  # noqa: E402

import rfi_checks  # noqa: E402
from rfi_checks import (  # noqa: E402
    Chunk,
    Finding,
    Page,
    dangling_references,
    fingerprint,
    normalize,
    open_item_notes,
    open_items,
    run_all,
    sheet_references,
    signature,
    unscheduled_marks,
)

SHARED = Path(__file__).resolve().parents[2] / "packages/shared/src/index.ts"


def page(pid, sheet, n=None, *, doc="doc-1", region=None, discipline=None):
    n = n if n is not None else int(re.sub(r"\D", "", pid) or 1)
    return Page(
        id=pid,
        document_id=doc,
        page_number=n,
        combined_page_number=n,
        sheet_number=sheet,
        region_text=region,
        discipline=discipline,
    )


def chunk(cid, pid, text, identifiers=()):
    return Chunk(id=cid, page_id=pid, text=text, bbox={"x": 1, "y": 2, "width": 3, "height": 4},
                 identifiers=tuple(identifiers))


# A structural set numbered S-101 .. S-103, the shape most of these tests use.
SET = [page("p1", "S-101"), page("p2", "S-102"), page("p3", "S-103")]


def index(pid="p1", sheets=("G-001", "S-101", "S-102", "S-103", "S-104", "A-101")):
    """The cover sheet's drawing list — the ISSUED set. A reference is only an
    RFI when the sheet it names is missing from this, not merely from the
    upload."""
    return chunk("index", pid, "SHEET INDEX\n" + "\n".join(f"{s} SHEET TITLE" for s in sheets))


# --- normalization -------------------------------------------------------------


def test_normalize_matches_the_identifier_index():
    # Same rule as cdip_identifiers(): upper, every separator gone.
    assert normalize("S-501") == "S501"
    assert normalize("s.100.0") == "S1000"
    assert normalize("PC-4") == "PC4"


def test_signature_is_the_shape_of_a_sheet_number():
    assert signature("S101") == ("S", 3, False)
    assert signature("S102A") == ("S", 3, True)
    assert signature("FP201") == ("FP", 3, False)
    assert signature("HELLO") is None


def test_fingerprint_is_the_finding_not_its_spelling():
    # "S501" and "S-501" are one missing sheet; a re-scan must not propose it twice.
    assert fingerprint("dangling_reference", normalize("S-501")) == fingerprint(
        "dangling_reference", normalize("S501")
    )
    assert fingerprint("dangling_reference", "S501") != fingerprint("dangling_reference", "S502")
    assert fingerprint("dangling_reference", "S501") != fingerprint("unscheduled_mark", "S501")


# --- sheet references ----------------------------------------------------------


@pytest.mark.parametrize(
    "text, token",
    [
        ("SEE 5/S-501 FOR PILE DETAIL", "S-501"),
        ("REFER TO SHEET S-501", "S-501"),
        ("SEE DETAIL 4 ON S-501", "S-501"),
        ("A/S501 TYP.", "S501"),
        ("see s-501", "S-501"),
    ],
)
def test_references_with_a_pointer_are_found(text, token):
    assert token in [t for t, _, _ in sheet_references(text)]


@pytest.mark.parametrize(
    "text",
    [
        "HSS8X8X3/8 COLUMN",  # a fraction inside a member size is not a callout
        "ASTM A36/A572 GR 50",  # a material grade, not detail 36 on sheet A572
        "ASTM A500/A501",
        "S-501",  # a sheet naming itself in its title block points at nothing
        "1/2\" GAP",
        "3/8 PLATE",
    ],
)
def test_text_without_a_pointer_is_not_a_reference(text):
    assert sheet_references(text) == []


def test_a_reference_to_a_missing_sheet_in_an_issued_discipline_is_high():
    chunks = [chunk("c1", "p1", "PILE CAP PER 5/S-501"), index()]
    findings, _ = dangling_references(SET, chunks)
    assert len(findings) == 1
    f = findings[0]
    assert f.check_type == "dangling_reference"
    assert f.confidence == "high"
    assert "S-501" in f.subject and "S-501" in f.question
    assert f.evidence[0]["sheetNumber"] == "S-101"
    assert f.evidence[0]["bbox"] == {"x": 1, "y": 2, "width": 3, "height": 4}


def test_a_reference_to_a_sheet_that_exists_is_not_a_finding():
    findings, _ = dangling_references(SET, [chunk("c1", "p1", "SEE 5/S-102")])
    assert findings == []


def test_a_column_mark_behind_a_slash_is_not_a_missing_sheet():
    # "5/C3" in a set numbered S-101: C3 has the wrong SHAPE to be a sheet here.
    findings, _ = dangling_references(SET, [chunk("c1", "p1", "SEE 5/C3 AT GRID 4")])
    assert findings == []


def test_a_suffix_that_differs_from_the_set_is_kept_as_low():
    # A set numbered S-101P referencing S-501: maybe another package's sheet,
    # maybe a missing one. Weaker evidence, not none — shown, not dropped.
    pages = [page("p1", "S-101P"), page("p2", "S-102P")]
    findings, _ = dangling_references(pages, [chunk("c1", "p1", "SEE 5/S-501"), index(sheets=("S-101P", "S-102P", "S-103P", "S-104P", "S-105P"))])
    assert [(f.facts["missingSheet"], f.confidence) for f in findings] == [("S-501", "low")]


def test_a_matching_suffix_is_not_downgraded():
    pages = [page("p1", "S-101P"), page("p2", "S-102P")]
    findings, _ = dangling_references(pages, [chunk("c1", "p1", "SEE 5/S-501P"), index(sheets=("S-101P", "S-102P", "S-103P", "S-104P", "S-105P"))])
    assert [f.confidence for f in findings] == ["high"]


def test_a_sheet_whose_number_was_misread_is_not_reported_missing():
    # S-104 exists; the classifier just failed to read its number. Its own
    # title-block text still says S-104.
    pages = SET + [page("p4", None, region="STRUCTURAL SECTIONS  S-104  REV 2")]
    findings, _ = dangling_references(pages, [chunk("c1", "p1", "SEE 2/S-104")])
    assert findings == []


def test_a_whole_missing_discipline_is_low_not_high():
    # No architectural sheet is in the project at all — most likely just not
    # uploaded, which is a note to the uploader rather than an RFI.
    findings, _ = dangling_references(SET, [chunk("c1", "p1", "SEE A-301 FOR FINISHES"), index(sheets=("G-001", "S-101", "S-102", "S-103", "S-104"))])
    assert [f.confidence for f in findings] == ["low"]


def test_a_sheet_of_older_dated_drawings_is_not_missing_anywhere_it_is_named():
    chunks = [chunk("c1", "p1", "LOADS FROM SMITH DRAWINGS DATED 07/19/2016 PER NOTE ON S-501."),
              chunk("c2", "p2", "WIND LOADS PER S-501"), index()]
    findings, notes = dangling_references(SET, chunks)
    assert findings == [] and any("older dated drawings" in n for n in notes)
    # A real reference to a missing sheet is still raised.
    assert dangling_references(SET, [chunk("c1", "p1", "SEE 5/S-501"), index()])[0]


def test_a_sample_callout_in_a_symbols_legend_is_not_a_reference():
    legend = chunk("c1", "p1", "DOOR IDENTIFICATION\nDETAIL REFERENCE\nMATCH LINE\nA1 / S-501\nSIM")
    findings, notes = dangling_references(SET, [legend, index()])
    assert findings == [] and any("symbols legend" in n for n in notes)
    legend = chunk("c1", "p1", "TAG REFERENCES \nCORRESPONDING \nVIEW \nA1 / S-501\nDENOTES")  # Solon A000
    assert dangling_references(SET, [legend, index()])[0] == []
    # Cooper ISD A201: the plan's own list of symbols prints its blank sample beside it. A pointer there still counts.
    symbols = "Floor Drain\nX/SXXX\n1/S-501\nSIM\nPartition Type - See schedule sheet S-502"
    findings, _ = dangling_references(SET, [chunk("c1", "p1", symbols), index()])
    assert [f.facts["missingSheet"] for f in findings] == ["S-502"]


def test_unread_pages_downgrade_high_to_medium_and_say_why():
    pages = SET + [page("p4", None)]
    findings, notes = dangling_references(pages, [chunk("c1", "p1", "SEE 5/S-501"), index()])
    assert [f.confidence for f in findings] == ["medium"]
    assert any("no sheet number read" in n for n in notes)


def test_with_no_sheet_index_a_missing_sheet_is_a_note_not_an_rfi():
    """The client's set: A3.32 says "REFER TO RAMP SECTIONS ON A5.14", and
    A5.14 is part of the issued set — it was simply not uploaded. Without the
    drawing list nothing can tell those apart, so nothing is proposed."""
    findings, notes = dangling_references(SET, [chunk("c1", "p1", "REFER TO RAMP SECTIONS ON S-514")])
    assert findings == []
    assert any("No sheet index" in n and "S-514" in n for n in notes)


# A dotted set (S1.1A .. S8.12), as Madison 9358 numbers its structural sheets.
DOTTED = [page("p1", "S1.2A"), page("p2", "S8.10"), page("p3", "S8.12")]


def dotted_index(pid="p3"):
    return chunk("index", pid, "SHEET INDEX\n" + "\n".join(
        f"{s} TITLE" for s in ("S0.01", "S1.2A", "S8.10", "S8.11", "S8.12", "L1", "L2")))


def test_a_stacked_callout_to_a_missing_sheet_is_found():
    # The callout bubble's text layer: "1" over "S8.13", no slash (Madison bidder RFI).
    plan = chunk("c1", "p1", "W16x31\n1\nS8.13\nSIM")
    findings, _ = dangling_references(DOTTED, [plan, dotted_index()])
    assert [f.facts["missingSheet"] for f in findings] == ["S8.13"]


def test_a_stacked_tag_written_unlike_the_sets_sheets_is_not_a_sheet():
    # "2" over "L-4" is a sink tag in a fixture schedule; the set writes L1, L2.
    sets = DOTTED + [page("p4", "L1"), page("p5", "L2")]
    table = chunk("c1", "p1", "3/4\"\n2\nL-4\n1/2\"\n4\nL5")
    findings, _ = dangling_references(sets, [table, dotted_index()])
    assert findings == []


def test_a_product_code_with_no_dot_in_a_dotted_set_is_not_a_sheet():
    # "RUBBER SHEET / S174 SMOKE" in a finish legend: SHEET is a material.
    legend = chunk("c1", "p1", "ENVIRE RUBBER SHEET\nS174 SMOKE")
    findings, _ = dangling_references(DOTTED, [legend, dotted_index()])
    assert findings == []


def test_numbered_index_rows_are_not_stacked_callouts():
    rows = chunk("index", "p3", "SHEET INDEX\n" + "\n".join(
        f"{i}\n{s}\nTITLE" for i, s in enumerate(("S0.01", "S1.2A", "S8.10", "S8.11", "S8.12", "S9.01"), 1)))
    findings, _ = dangling_references(DOTTED, [rows])
    assert findings == []


def test_a_sheet_the_index_lists_was_issued_and_merely_not_uploaded():
    chunks = [chunk("c1", "p1", "SEE 5/S-104"), index()]  # S-104 is listed, not uploaded
    findings, notes = dangling_references(SET, chunks)
    assert findings == []
    assert any("listed in the sheet index but were not uploaded" in n and "S-104" in n for n in notes)


def test_a_page_mentioning_a_drawing_list_is_not_the_index():
    # Fewer than MIN_INDEX_ENTRIES sheet numbers: a note, not the list.
    note = chunk("n", "p2", "SEE SHEET INDEX ON G-001 AND S-101")
    assert rfi_checks.sheet_index(SET, [note]) is None
    assert rfi_checks.sheet_index(SET, [index()]) == {"G001", "S101", "S102", "S103", "S104", "A101"}
    # Cooper ISD G101 is titled "Index" and nothing more; a sentence with the word is no heading.
    listed = "\n".join(f"{x}\nTITLE" for x in ("G-001", "S-101", "S-102", "S-103", "S-104"))
    assert len(rfi_checks.sheet_index(SET, [chunk("i", "p3", listed + "\nIndex")])) == 5
    assert rfi_checks.sheet_index(SET, [chunk("i", "p3", listed + "\nVALVE INDEX BY OWNER")]) is None
    # A reference made ON the cover sheet is not an index entry...
    noted = chunk("note", "p1", "SEE A-301 FOR FINISHES")
    assert "A301" not in rfi_checks.sheet_index(SET, [index(), noted])
    # ...but a sheet both listed and referenced there is still listed.
    both = chunk("both", "p1", "SHEET INDEX\n" + "\n".join(f"{x} TITLE" for x in ("A-301", "S-101", "S-102", "S-103", "G-001")) + "\nSEE A-301")
    assert "A301" in rfi_checks.sheet_index(SET, [both])


def test_a_project_with_no_sheet_numbers_skips_the_check_out_loud():
    findings, notes = dangling_references([page("p1", None)], [chunk("c1", "p1", "SEE 5/S-501")])
    assert findings == []
    assert any("skipped" in n for n in notes)


def test_the_meaning_of_ref_in_an_abbreviation_list_points_at_nothing():
    """VIEW Academy G001: "REF." / "REFERENCE or REFER TO" beside the index entry C1.07.09."""
    assert rfi_checks.sheet_references("REF.\nREFERENCE or REFER TO\nC1.07.09") == []
    assert [r[0] for r in rfi_checks.sheet_references("REFER TO C1.07.09")] == ["C1.07.09"]


def test_one_missing_sheet_referenced_everywhere_is_one_finding():
    pages = [page(f"p{i}", f"S-10{i}") for i in range(1, 9)]
    chunks = [chunk(f"c{i}", f"p{i}", "SEE 5/S-501") for i in range(1, 9)] + [index()]
    findings, _ = dangling_references(pages, chunks)
    assert len(findings) == 1
    assert len(findings[0].evidence) == rfi_checks.MAX_EVIDENCE



def test_a_missing_sheet_shows_every_sheet_pointing_at_it_before_repeats():
    # 9358: three callouts on S1.2B crowded S1.2A, the sheet a bidder asked about, out of the evidence.
    pages = [page(f"p{i}", f"S-10{i}") for i in range(1, 6)]
    chunks = [chunk(f"c1{k}", "p1", "SEE 5/S-501") for k in range(4)]
    chunks += [chunk(f"c{i}", f"p{i}", "SEE 5/S-501") for i in range(2, 6)] + [index()]
    findings, _ = dangling_references(pages, chunks)
    assert sorted(e["sheetNumber"] for e in findings[0].evidence) == ["S-101", "S-102", "S-103", "S-104", "S-105"]

# --- marks missing from their schedule -----------------------------------------


SCHEDULE_TEXT = "PILE CAP SCHEDULE\nMARK SIZE REINF\nPC1 6'X6' #8@12\nPC2 8'X8' #9@12\nPC3 10'X10' #9@10"


def mark_project(plan_texts, *, schedule_ids=("PC1", "PC2", "PC3")):
    pages = [page("p1", "S-101"), page("p2", "S-102"), page("p5", "S-501")]
    chunks = [chunk("sched", "p5", SCHEDULE_TEXT, schedule_ids)]
    for i, (pid, text, ids) in enumerate(plan_texts):
        chunks.append(chunk(f"plan{i}", pid, text, ids))
    return pages, chunks


def test_a_mark_missing_from_its_schedule_is_found():
    pages, chunks = mark_project([("p1", "PC4 AT GRID 7/D", ["PC4"])])
    findings, _ = unscheduled_marks(pages, chunks)
    assert [f.facts["mark"] for f in findings] == ["PC4"]
    f = findings[0]
    assert f.confidence == "medium"  # one call-out could still be a stray note
    assert "PILE CAP SCHEDULE" in f.question
    roles = [e["role"] for e in f.evidence]
    assert roles == ["finding", "context"], "the schedule it is missing from is shown too"


def test_a_mark_called_out_twice_is_high():
    pages, chunks = mark_project([("p1", "PC4 AT 7/D", ["PC4"]), ("p2", "PC-4 AT 9/D", ["PC4"])])
    findings, _ = unscheduled_marks(pages, chunks)
    assert [f.confidence for f in findings] == ["high"]


def test_a_mark_that_is_in_the_schedule_is_not_a_finding():
    pages, chunks = mark_project([("p1", "PC2 AT GRID 7/D", ["PC2"])])
    assert unscheduled_marks(pages, chunks)[0] == []


def test_a_schedule_split_across_chunks_still_counts_its_second_half():
    # The continuation chunk has no word SCHEDULE; it is on the schedule's
    # PAGE, and that is what counts.
    pages, chunks = mark_project([("p1", "PC4 AT GRID 7/D", ["PC4"])])
    chunks.append(chunk("sched-2", "p5", "PC4 12'X12' #10@10", ["PC4"]))
    assert unscheduled_marks(pages, chunks)[0] == []


def test_no_schedule_means_no_findings_and_a_note():
    pages = [page("p1", "S-101")]
    findings, notes = unscheduled_marks(pages, [chunk("c1", "p1", "PC4 AT 7/D", ["PC4"])])
    assert findings == []
    assert any("no schedule" in n for n in notes)


def test_one_scheduled_mark_is_not_a_schedule():
    pages, chunks = mark_project([("p1", "PC4 AT 7/D", ["PC4"])], schedule_ids=("PC1",))
    assert unscheduled_marks(pages, chunks)[0] == []


def test_a_mark_the_wrong_shape_for_its_schedule_is_ignored():
    # A slab schedule of S1, S2 says nothing about S501, which is a sheet.
    pages = [page("p1", "S-101"), page("p5", "S-102")]
    chunks = [
        chunk("sched", "p5", "SLAB SCHEDULE S1 6\" S2 8\"", ["S1", "S2"]),
        chunk("plan", "p1", "SEE S501", ["S501"]),
    ]
    assert unscheduled_marks(pages, chunks)[0] == []


def test_sheet_numbers_are_never_marks():
    # A small set numbered P1..P3 beside a fixture schedule of P4..P6: the sheet
    # numbers share the family AND the shape, so only the exclusion stops
    # "SEE P2" reading as a fixture missing from its schedule.
    pages = [page("p1", "P1"), page("p2", "P2"), page("p3", "P3")]
    chunks = [
        chunk("sched", "p3", "PLUMBING FIXTURE SCHEDULE P4 WC P5 LAV P6 SINK", ["P4", "P5", "P6"]),
        chunk("plan", "p1", "RISER, SEE P2", ["P2"]),
    ]
    assert unscheduled_marks(pages, chunks)[0] == []


def test_an_indexed_mark_the_text_does_not_show_is_skipped():
    # Nothing to quote means nothing for a reviewer to check.
    pages, chunks = mark_project([("p1", "UNRELATED TEXT", ["PC4"])])
    assert unscheduled_marks(pages, chunks)[0] == []


def test_a_note_pointing_at_a_schedule_does_not_make_the_page_a_schedule():
    """The client's SR-25: a forming plan carrying stud rails SR-1, SR-2 and
    the note "SR-X DENOTES STUD RAILS. FOR STUD RAIL SCHEDULE AND DETAILS SEE
    SHEET S5.131" (plus a small LEVEL SCHEDULE table) was read as THE stud rail
    schedule, so SR-25 on the next plan was "missing from the Level Schedule".
    The real schedule is on S5.131, which is not in this set — so there is
    nothing to check SR-25 against, and nothing to report."""
    pages = [page("p1", "S2.103"), page("p2", "S2.107")]
    chunks = [
        chunk(
            "plan1", "p1",
            "LEVEL SCHEDULE\nLEVEL 3 28'-0\"\nLEVEL 4 38'-0\"\n"
            "8. SR-X DENOTES STUD RAILS. FOR STUD RAIL SCHEDULE AND DETAILS SEE SHEET S5.131.\nSR-1 SR-2 AT C/4",
            ["SR1", "SR2"],
        ),
        chunk("plan2", "p2", "SR-25 AT D/5", ["SR25"]),
    ]
    findings, notes = unscheduled_marks(pages, chunks)
    assert findings == []
    assert any("no schedule" in n for n in notes)


def test_a_mark_is_checked_only_against_a_schedule_named_for_its_family():
    # Two LEVEL entries do not make a LEVEL SCHEDULE a stud rail schedule.
    pages = [page("p1", "S2.103"), page("p2", "S2.107")]
    chunks = [
        chunk("sched", "p1", "LEVEL SCHEDULE SR-10 SR-11", ["SR10", "SR11"]),
        chunk("plan", "p2", "SR-25 AT D/5", ["SR25"]),
    ]
    assert unscheduled_marks(pages, chunks)[0] == []
    # ...while the stud rail schedule itself still checks it.
    chunks[0] = chunk("sched", "p1", "DECON STUDRAIL SCHEDULE SR-10 SR-11", ["SR10", "SR11"])
    assert [f.facts["mark"] for f in unscheduled_marks(pages, chunks)[0]] == ["SR-25"]  # as printed


def test_a_fastener_type_is_not_a_door_missing_from_the_door_schedule():
    """The client's S8: "TYPE S-8 PAN HEAD STEEL SCREWS" on three UL assembly
    sheets, reported as a mark missing from the door schedule."""
    pages = [page("p1", "A1.06"), page("p2", "A1.08"), page("p9", "A1.24")]
    screws = "ATTACH LEAD BATTEN STRIPS WITH TYPE S-8 PAN HEAD STEEL SCREWS 12 IN. OC"
    chunks = [
        chunk("sched", "p9", "DOOR SCHEDULE S1 S2 S3", ["S1", "S2", "S3"]),
        chunk("a", "p1", screws, ["S8"]),
        chunk("b", "p2", screws, ["S8"]),
    ]
    assert unscheduled_marks(pages, chunks)[0] == []
    # Neither rule alone is relied on: under a schedule that DOES name the S
    # family, the screw is still not a mark.
    chunks[0] = chunk("sched", "p9", "STOREFRONT SCHEDULE S1 S2 S3", ["S1", "S2", "S3"])
    assert unscheduled_marks(pages, chunks)[0] == []


def test_a_secondary_grid_line_is_not_a_mark():
    """The client's full scan: grid line F.7 (indexed as F7, since the
    identifier index strips separators) was proposed as "Mark F7 missing from
    the concrete finish schedule" on four sheets — every quote a grid bubble."""
    pages = [page("sched", "A1.05"), page("p1", "A3.25"), page("p2", "A3.22")]
    chunks = [
        chunk("s", "sched", "FLOOR FINISH SCHEDULE F1 F2 F3", ["F1", "F2", "F3"]),
        chunk("a", "p1", "E F F.7 G.9 H", ["F7"]),
        chunk("b", "p2", "GRID F.7", ["F7"]),
    ]
    assert unscheduled_marks(pages, chunks)[0] == []
    # The same mark written as a mark is still checked.
    chunks[2] = chunk("b", "p2", "FINISH F7 AT CORRIDOR", ["F7"])
    assert [f.facts["mark"] for f in unscheduled_marks(pages, chunks)[0]] == ["F7"]


def jetright(plan_text, plan_ids, *, plan_discipline="structural", plan_page="p67", plan_sheet="S2.01"):
    """JETRIGHT's S1.02: the heading "FOOTING SCHEDULE" is a text block of its
    own, and the rows (F5.0 ... F11.0B) are separate blocks under it."""
    pages = [
        Page("p66", "doc", 66, 66, "S1.02", discipline="structural"),
        Page(plan_page, "doc", 67, 67, plan_sheet, discipline=plan_discipline),
    ]
    heading = Chunk("h", "p66", "FOOTING SCHEDULE\n", {"x": 949, "y": 220, "width": 120, "height": 12})
    rows = Chunk(
        "r", "p66", "F5.0\n2' - 0\"\n6#5 T&B\nF5.0B\nF7.0\n7#6 T&B\nF8.0\nF11.0\nF11.0B\n",
        {"x": 873, "y": 299, "width": 300, "height": 140}, ("F50", "F50B", "F70", "F80", "F110", "F110B"),
    )
    plan = Chunk("plan", plan_page, plan_text, {"x": 10, "y": 10, "width": 50, "height": 50}, tuple(plan_ids))
    return pages, [heading, rows, plan]


def test_a_dotted_footing_mark_missing_from_a_schedule_printed_apart_from_its_heading():
    """Astra's JR-001, which this check could not see: the heading and the rows
    were different blocks, and F6.0 has a dot."""
    pages, chunks = jetright("F5.0 F7.0 F6.0 F8.0 F6.0", ["F50", "F70", "F60", "F80"])
    findings, _ = unscheduled_marks(pages, chunks)
    assert [f.facts["mark"] for f in findings] == ["F6.0"]
    assert "F5.0, F7.0" in findings[0].question, "the schedule is quoted as printed"


def test_a_plain_mark_beside_a_dotted_schedule_is_not_its_dotted_twin():
    """F10 on a plan is not F1.0 in a schedule that writes F5.0, F7.0."""
    pages, chunks = jetright("F5.0 AT 3/B. FINISH F10.", ["F50", "F10"])
    assert unscheduled_marks(pages, chunks)[0] == []


def test_a_schedule_speaks_only_for_its_own_discipline():
    pages, chunks = jetright("F6.0 TYPE", ["F60"], plan_discipline="architectural", plan_sheet="A6.01")
    assert unscheduled_marks(pages, chunks)[0] == []


def test_a_sheet_using_the_letters_for_something_else_is_not_checked():
    """A3.01, the roof plan, labels R4, R7 ... R18 beside a railing schedule of
    R1..R6: eleven 'missing railings' that are not railings."""
    pages = [Page("s", "doc", 55, 55, "A5.32", discipline="architectural"),
             Page("roof", "doc", 43, 43, "A3.01", discipline="architectural")]
    chunks = [
        Chunk("h", "s", "RAILING SCHEDULE", {"x": 752, "y": 78, "width": 100, "height": 12}),
        Chunk("r", "s", "R1 R2 R3 R4 R5 R6", {"x": 186, "y": 124, "width": 300, "height": 200},
              ("R1", "R2", "R3", "R4", "R5", "R6")),
        Chunk("p", "roof", "R4 R7 R8 R9 R11 R13 R18", None, ("R4", "R7", "R8", "R9", "R11", "R13", "R18")),
    ]
    assert unscheduled_marks(pages, chunks)[0] == []
    # One stray mark on a sheet that otherwise uses the schedule is still found.
    chunks[2] = Chunk("p", "roof", "R1 R2 R4 R7", None, ("R1", "R2", "R4", "R7"))
    assert [f.facts["mark"] for f in unscheduled_marks(pages, chunks)[0]] == ["R7"]


def test_an_insulation_rating_is_not_a_mark():
    pages = [Page("s", "doc", 55, 55, "A5.32", discipline="architectural"),
             Page("w", "doc", 70, 70, "A6.02", discipline="architectural")]
    chunks = [
        Chunk("h", "s", "RAILING SCHEDULE R1 R2 R3", None, ("R1", "R2", "R3")),
        Chunk("p", "w", "INSULATION BY PEMB SUPPLIER - R-13 MIN.", None, ("R13",)),
    ]
    assert unscheduled_marks(pages, chunks)[0] == []


def test_a_schedule_title_does_not_run_across_a_line_break():
    assert rfi_checks.schedule_titles("EXPOSED SLAB EDGE: SMOOTH FINISH\nCONCRETE FINISH SCHEDULE") == [
        "CONCRETE FINISH SCHEDULE"
    ]


def test_schedule_titles_are_headings_not_pointers():
    assert rfi_checks.schedule_titles("PILE CAP SCHEDULE") == ["PILE CAP SCHEDULE"]
    assert rfi_checks.schedule_titles("FOR STUD RAIL SCHEDULE AND DETAILS SEE SHEET S5.131") == []
    assert rfi_checks.schedule_titles("REFER TO PILE CAP SCHEDULE ON S5.131") == []
    assert rfi_checks.schedule_titles("COLUMN SCHEDULE SEE S5.1") == []


@pytest.mark.parametrize(
    "title, family, names",
    [
        ("PILE CAP SCHEDULE", "PC", True),
        ("DECON STUDRAIL SCHEDULE", "SR", True),
        ("SHEAR WALL SCHEDULE", "SW", True),
        ("COLUMN SCHEDULE", "C", True),
        ("LEVEL SCHEDULE", "SR", False),
        ("DOOR SCHEDULE", "S", False),
        # One letter must be the head noun, spelled out: CAP is three letters,
        # and a one-letter family is the initial of too many words otherwise.
        ("PILE CAP SCHEDULE", "C", False),
        ("CIP CONCRETE COLUMN SCHEDULE", "C", True),
        ("CLASS B TENSION SPLICE SCHEDULE", "C", False),  # UT Law: columns C-12 "missing" from it
        ("CMU SCHEDULE", "C", False),
        ("FOOTING SCHEDULE", "PC", False),
    ],
)
def test_a_schedule_title_names_its_mark_family(title, family, names):
    assert rfi_checks.title_names_family(title, family) is names


# --- open items --------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, confidence",
    [
        ("BEAM SIZE TBD", "high"),
        ("BEAM SIZE T.B.D.", "high"),
        ("ELEVATION TO BE DETERMINED", "high"),
        ("FINISH TBC", "medium"),
        ("ANCHOR EMBED ???", "medium"),
        ('(4) #5 A706 HOOKED BAR x XX"', "medium"),
        ('MAXIMUM OF X\'-XX" OC', "medium"),
        ("SEE x/Sxxx FOR JOINT INFORMATION", "medium"),
        ("SEE __/S___ FOR ADDITIONAL INFORMATION", "medium"),
        ("REFER TO DETAIL 5/S-XXX", "medium"),
        ("CAP PLATE. SEE ______", "medium"),
    ],
)
def test_open_item_markers(text, confidence):
    hits = open_items(text)
    assert len(hits) == 1, hits
    assert hits[0][2] == confidence


def test_overlapping_patterns_report_once_at_the_stronger_confidence(monkeypatch):
    # No two patterns overlap today; this guards the list as it grows.
    weak = (re.compile(r"\bELEV TBD\b"), "low", "weak")
    strong = (re.compile(r"\bELEV\b"), "high", "strong")
    monkeypatch.setattr(rfi_checks, "_OPEN_ITEM_PATTERNS", [weak, strong])
    assert [h[2] for h in open_items("ELEV TBD")] == ["high"]
    monkeypatch.setattr(rfi_checks, "_OPEN_ITEM_PATTERNS", [strong, weak])
    assert [h[2] for h in open_items("ELEV TBD")] == ["high"]


@pytest.mark.parametrize(
    "text",
    ["STBD SIDE", "TBDX", "WHAT? YES", "VIFTER", "VERIFY IN FIELD", "DIM V.I.F.",
     "TRAFFIC BEARING (T.B.C.O.)",
     "FLOOR ELEVATION X'-X\"", "XXX'-X\" FLOOR ELEVATION SYMBOL", "3XX\" BOX",
     "DETAIL REFERENCE X/SXXX", "REFER TO X/S3000-1 FOR DOWELS", "SEE 5/S800", "PER X/Y RATIO"],  # C-301: a cover rating, not "to be confirmed"
)
def test_look_alikes_are_not_open_items(text):
    assert open_items(text) == []


def test_a_detail_reference_left_as_number_signs_is_open():
    assert len(open_items("JOINT EACH SIDE - SEE DETAIL #/DS#")) == 1


OLD_NOTES = (
    "FOOTINGS - SEE H/DS1, J/DS1\nSEE LINTEL SCHEDULE ON SHEET S3.\nREINFORCEMENT PER DETAIL D/DS3 AT CORNERS\n"
    "SEE SHEET S-102 FOR SLABS"
)


def test_notes_naming_an_earlier_sheet_numbering_are_one_finding():
    """Madison 9740: S101 .. S503 send the reader to DS1, DS3, S1, S3 ..."""
    found = rfi_checks.dangling_references(SET, [chunk("c1", "p1", OLD_NOTES)])[0]
    assert [f.facts["missingSheet"] for f in found] == ["DS1, DS3, S3"]
    assert found[0].confidence == "high" and found[0].evidence


@pytest.mark.parametrize("text", [
    "SEE H/DS1\nSEE SHEET S3",  # two can be a series name or another project's sheet
    "COLUMN C3 AT 5/C3, PIER P4, FOOTING F9",  # marks: no pointer word
])
def test_a_few_short_numbers_are_not_an_earlier_numbering(text):
    assert rfi_checks.old_numbering(SET, [chunk("c1", "p1", text)]) == []


def test_the_same_note_on_many_sheets_is_one_open_item():
    pages = [page(f"p{i}", f"S-10{i}") for i in range(1, 9)]
    chunks = [chunk(f"c{i}", f"p{i}", "GENERAL NOTES\nTOP OF PILE ELEV TBD") for i in range(1, 9)]
    findings, _ = open_item_notes(pages, chunks)
    assert len(findings) == 1
    assert len(findings[0].evidence) == rfi_checks.MAX_EVIDENCE
    assert findings[0].facts["note"] == "TOP OF PILE ELEV TBD"


def test_an_unfilled_reference_asks_for_the_reference():
    # 9358 S1.1A's slab joint note, and 9361 L1.1's bare "SEE X/CXXX" under what it is about.
    pages = [page("p1", "S1.1A"), page("p2", "L1.1")]
    note = "ASPECT RATIO LESS THAN 1.5 AND ACUTE ANGLES LESS THAN 45 DEGREES AVOIDED. SEE x/Sxxx FOR JOINT INFORMATION."
    found, _ = open_item_notes(pages, [chunk("c1", "p1", note), chunk("c2", "p2", '6" CONCRETE,\nSEE X/CXXX')])
    assert [f.subject for f in found] == [
        'Open item on L1.1: "6" CONCRETE, SEE X/CXXX"', 'Open item on S1.1A: "…SEE x/Sxxx FOR JOINT INFORMATION."']
    assert all(f.question.endswith("Please give the reference, or provide the detail.") for f in found)


@pytest.mark.parametrize(
    "text",
    [
        "ALL DIMENSIONS TO BE CONFIRMED BY CONTRACTOR",
        "CONNECTION TO BE DETERMINED BY FABRICATOR",
        "ANCHOR LAYOUT TBD PER SHOP DRAWINGS",
        "FINAL ELEVATION TO BE CONFIRMED IN FIELD",
        # Victaulic E0.1: the owner's selection, against a priced allowance.
        "DECORATIVE WALL SCONCE AT FRONT ENTRANCE TO BE DETERMINED BY OWNER",
        "TBD (to be determined) Provide a $2,500.00 allowance for light fixture cost",
        # Madison 7662 A151, A101.1: the note carries on under the marker.
        "FINAL HEIGHT \nTO BE DETERMINED BY \nARCHITECT IN THE FIELD",
        "FINAL LOCATION TO BE DETERMINED \nWITH ARCHITECT/OWNER THROUGH \nSHOW DRAWING PROCESS",
        # Building 615 S-001: settled where the hole is drilled.
        "FOR CASING IF REQUIRED (TO BE DETERMINED ON JOB SITE BY \nSOILS ENGINEER)",
    ],
)
def test_an_open_item_handed_to_another_party_is_not_an_rfi(text):
    """An RFI asks the designer what the documents cannot answer. A note that
    hands the item to the contractor, a fabricator or a submittal is their
    work, settled through that channel."""
    findings, notes = open_item_notes([page("p1", "S-101")], [chunk("c1", "p1", text)])
    assert findings == []
    assert any("not a question for the designer" in n for n in notes)


def test_titus_tbd_is_a_diffuser_model_and_a_note_left_to_the_architect_stays_open():
    found, _ = open_item_notes([page("p1", "M600")], [chunk("c1", "p1", "WHITE\nTITUS\nTBD\nNOTE 1\n| TITUS | TBD |")])
    assert found == []
    found, _ = open_item_notes([page("p1", "S-101")], [chunk("c1", "p1", "SLAB EDGE TO BE DETERMINED BY\nARCHITECT")])
    assert len(found) == 1


def test_a_designer_open_item_on_the_next_line_is_still_found():
    # The hand-off applies to its own note, not to its neighbour.
    text = "1. DIMENSIONS TO BE CONFIRMED BY CONTRACTOR\n2. BEAM SIZE TBD"
    findings, _ = open_item_notes([page("p1", "S-101")], [chunk("c1", "p1", text)])
    assert [f.facts["note"] for f in findings] == ["2. BEAM SIZE TBD"]


def test_open_items_are_ordered_strongest_first():
    pages = [page("p1", "S-101")]
    chunks = [chunk("c1", "p1", "SLAB EDGE TBC\nBEAM TBD")]
    findings, _ = open_item_notes(pages, chunks)
    assert [f.confidence for f in findings] == ["high", "medium"]


# --- running them ------------------------------------------------------------------


def test_the_cap_keeps_the_strongest_and_says_so(monkeypatch):
    monkeypatch.setattr(rfi_checks, "MAX_FINDINGS_PER_CHECK", 3)
    pages = [page("p1", "S-101")]
    text = "\n".join([f"ITEM {i} TBD" for i in range(5)] + ["SLAB EDGE TBC"])
    findings, notes = open_item_notes(pages, [chunk("c1", "p1", text)])
    assert len(findings) == 3
    assert all(f.confidence == "high" for f in findings)
    assert any("only the 3 strongest are listed" in n for n in notes)


def test_run_all_runs_every_check():
    from dataclasses import replace as dataclasses_replace
    from rfi_grid import GridSystem

    pages, chunks = mark_project([("p1", "PC4 AT 7/D. SEE 5/S-509. PILE TIP TBD. EF-1 400 CFM", ["PC4"])])
    # The index is a cover sheet of its own; an index page is neither plan nor schedule.
    pages.append(page("p0", "G-001"))
    chunks.append(index(pid="p0", sheets=("G-001", "S-101", "S-102", "S-501", "S-502", "S-503")))
    chunks.append(chunk("fan", "p2", "EF-1 450 CFM"))
    # A forming-plan series with Level 3 missing, which the PT series shows.
    chunks.append(chunk("fp", "p2", "FORMING PLAN - LEVEL 2\nPT PLAN - LEVEL 2-5"))
    chunks.append(chunk("fp4", "p5", "FORMING PLAN - LEVEL 4\nFORMING PLAN - LEVEL 5"))
    # Accessory tags named on the drawings, and TA-01 drawn with no name.
    chunks.append(chunk("ta", "p2", "GRAB BARS, TA-02\nMIRROR, TA-03\nCOAT HOOK, TA-04\nTA-01"))
    # A door schedule listing 105D-4, and a plan tagging the room's other doors but not it.
    pages.append(dataclasses_replace(page("p7", "A-101"), sheet_kind="plan"))
    pages.append(page("p8", "A-601"))
    chunks.append(chunk("ds", "p8", "DOOR SCHEDULE\n105D-1\n105D-2\n105D-3\n105D-4\n101A\n102A"))
    chunks.append(chunk("dp", "p7", "105D-1\n105D-2\n105D-3\n101A\n102A"))
    # A base plate schedule beside the pile cap schedule, called out on no drawing.
    chunks.append(chunk("bps", "p5", "BASE PLATE SCHEDULE\nBP1 (4) 3/4\" DIA\nBP2 (4) 3/4\" DIA", ["BP1", "BP2"]))
    # Two disciplines' notes sending the reader to each other for the ledge elevation.
    pages.append(dataclasses_replace(page("p9", "S-201"), discipline="structural"))
    pages.append(dataclasses_replace(page("p10", "A-401"), discipline="architectural"))
    chunks.append(chunk("dl1", "p9", "SEE ARCH FOR LEDGE ELEVATIONS, TYP"))
    chunks.append(chunk("dl2", "p10", "CONCRETE LEDGE - SEE STRUCTURAL FOR ELEVATIONS"))
    # One sump pit, 2'-6" deep in the structural detail and 36" in the plumbing schedule.
    pages.append(dataclasses_replace(page("p11", "P-600"), discipline="plumbing"))
    chunks.append(chunk("sp1", "p9", "24\"x24\"x2'-6\" DEEP SUMP PIT"))
    chunks.append(chunk("sp2", "p11", "PROVIDE WITH 36\" DEEP, 24\" DIAMETER SUMP BASIN"))
    # A flight of 16 risers at 7", which is 9'-4", dimensioned 9'-7".
    chunks.append(chunk("st", "p10", "16 RISERS @ 7\" = 9' - 7\""))
    # A 6" slab on grade on an architectural section where structural gives only 4".
    chunks.append(chunk("sg1", "p10", "6\" CONCRETE SLAB ON GRADE"))
    chunks.append(chunk("sg2", "p9", "4\" CONCRETE SLAB ON GRADE"))
    # A trench drain at 4000 psi on one sheet and 5000 psi on another: element_value_conflict.
    chunks.append(chunk("tv1", "p9", "TRENCH DRAIN 4000 PSI"))
    chunks.append(chunk("tv2", "p11", "TRENCH DRAIN 5,000 PSI"))
    # The second floor marked at two heights: level_elevation_conflict.
    chunks.append(chunk("lv1", "p9", "SECOND FLOOR\n114'-0\""))
    chunks.append(chunk("lv2", "p11", "SECOND FLOOR\n114'-8\""))
    # A footing top as high as the slab: footing_top_at_slab.
    chunks.append(chunk("ft1", "p9", "TOP OF SLAB = 100'-0\"\nTOF 98'-8\"\nTOF 97'-4\"\nTOF 100'-0\""))
    # A keyway 7'-0" deep in the plan note at F9 and 7'-6" in F9's schedule row.
    chunks.append(chunk("kw1", "p9", "AT 'F9' FOOTING:\nEXTEND KEYWAY TO 7'-0\"\nBELOW TOP OF FTG."))
    chunks.append(chunk("kw2", "p12", "F8\nEXTEND KEYWAY 4'-0\" BELOW T.O. FOOTING\nF9\nEXTEND KEYWAY 7'-6\" BELOW TOP OF FOOTING"))
    # Roof deck RD-1 scheduled on one structural sheet, marked on another, in a set with no roof plan.
    pages.append(dataclasses_replace(page("p12", "S-401"), discipline="structural"))
    chunks.append(chunk("rd1", "p12", "TYPICAL WALL SECTION SHOWN HERE. " * 20))
    chunks.append(chunk("rd2", "p12", "METAL DECK SCHEDULE\nRD-1/ELEVATOR ROOF"))
    chunks.append(chunk("rd3", "p9", "RD-1"))
    # A concrete bollard no sheet details (both disciplines' sheets read), and the floor tied to 862.00' two ways.
    filler = "TYPICAL WALL SECTION SHOWN HERE. " * 20
    chunks.append(chunk("nd1", "p9", filler + "101'-0\" = 862.00'"))
    chunks.append(chunk("nd2", "p10", filler + "CONCRETE FILLED BOLLARD\n100'-0\" = CIVIL 862.00'"))
    # A base plate sized by a column schedule, every structural sheet of the index uploaded and none holding one.
    pages += [page("p13", "S-502"), page("p14", "S-503")]
    chunks.append(chunk("cs", "p12", "BASE PLATE\n(SEE COLUMN SCHEDULE)"))
    # A fire test pit the architect draws, delegates and leaves with nothing under it; a wall joint at grid 17.
    pages.append(dataclasses_replace(page("p15", "A-003"), discipline="architectural"))
    chunks.append(chunk("pit", "p15", "FIRE TEST PIT\nDESIGN OF CONCRETE FIRE TEST PIT DELEGATED TO CONTRACTOR\n12\" THICK SLAB #6@12\""))
    chunks.append(chunk("pit2", "p15", filler))
    chunks.append(chunk("ej", "p10", "WALL EXP. JOINT DETAIL @ GRID 17"))
    # New footings matched to the existing building's, and no sheet joining them: existing_foundation_joint.
    chunks.append(chunk("xf", "p9", "BOTTOM OF NEW\nFOOTING TO MATCH\nBOTTOM OF EXIST.\nFOOTING, TYP."))
    # An HSS8x8 column on the foundation plan and a base plate schedule without it: base_plate_missing.
    chunks.append(chunk("bp1", "p9", "FOUNDATION PLAN - EAST\nHSS8X8X1/2"))
    chunks.append(chunk("bp2", "p12", "COLUMN BASE PLATE SCHEDULE\nHSS4X4\nHSS5X5"))
    rows = {"1": 100.0, "2": 330.0, "3": 470.0, "4": 800.0}
    grids = [
        GridSystem(pages[0].id, "blue 27pt", {}, rows),
        GridSystem(pages[0].id, "grey 18pt", {}, {"2": 100.0, "3": 330.0, "4": 470.0, "5": 800.0}),
    ]
    import dataclasses

    pages[0] = dataclasses.replace(pages[0], illegible_pictures=(COARSE,))
    findings, _ = run_all(pages, chunks, grids)
    # The pair checks need sheets the scan lined up (test_geometry_checks), the
    # PDF checks a sheet's drawing (test_element_marks).
    assert {f.check_type for f in findings} == (
        set(rfi_checks.CHECK_TYPES) - set(rfi_checks.PAIR_CHECK_TYPES) - set(rfi_checks.PDF_CHECK_TYPES))


def test_run_all_says_when_the_grid_check_could_not_look():
    """No grids read and no grids found are different answers."""
    pages, chunks = mark_project([("p1", "PILE TIP TBD", [])])
    _, notes = run_all(pages, chunks, None)
    assert any("Grid check did not run" in n for n in notes)
    _, notes = run_all(pages, chunks, [])
    assert any("found no grid bubbles" in n for n in notes)


def test_check_types_match_the_labels_the_ui_renders():
    """A check the UI has no label for renders as its raw key."""
    source = SHARED.read_text()
    block = re.search(r"export const RFI_CHECK_LABELS = \{(.*?)\} as const;", source, re.S)
    assert block, "RFI_CHECK_LABELS not found in @cdip/shared"
    keys = set(re.findall(r"^\s*(\w+):", block.group(1), re.M))
    assert keys == set(rfi_checks.CHECK_TYPES) | set(rfi_checks.REVIEW_CHECK_TYPES)


def test_the_column_check_writes_a_labelled_type():
    import rfi_columns

    assert rfi_columns.CHECK_TYPE in rfi_checks.CHECK_TYPES


# --- one tag, two ratings ------------------------------------------------------


def three_sheets(*texts):
    pages = [Page(f"p{i}", "doc", i, i, sheet) for i, sheet in enumerate(("P0.02", "P1.03", "P1.04"), start=1)]
    return pages, [Chunk(f"c{i}", f"p{i}", text, None) for i, text in enumerate(texts, start=1)]


def test_one_tag_with_two_ratings_on_two_sheets_is_found():
    """Astra's JR-002 on JETRIGHT: RTU-3 at 80 MBH on the gas riser and the
    mezzanine piping plan, 100 MBH on the roof piping plan."""
    pages, chunks = three_sheets("UP TO\nRTU-3 \n80MBH", "UP TO RTU-3 80MBH", "RTU-3\n100 MBH\nRTU-2 80MBH")
    findings, _ = rfi_checks.tag_value_conflicts(pages, chunks)
    assert len(findings) == 1
    f = findings[0]
    assert f.facts["tag"] == "RTU-3" and f.confidence == "high"  # two sheets agree, one does not
    assert f.question.startswith("RTU-3 is labelled 80 MBH on P0.02, P1.03; 100 MBH on P1.04.")
    assert {e["sheetNumber"] for e in f.evidence} == {"P0.02", "P1.03", "P1.04"}


def test_agreeing_ratings_and_other_tags_are_not_findings():
    pages, chunks = three_sheets("RTU-3 80MBH", "RTU-3 80 MBH", "RTU-2 100 MBH")
    assert rfi_checks.tag_value_conflicts(pages, chunks)[0] == []


def test_two_values_on_one_sheet_are_two_quantities_not_a_conflict():
    pages = [Page("p1", "doc", 1, 1, "M0.02"), Page("p2", "doc", 2, 2, "P1.04")]
    chunks = [Chunk("a", "p1", "RTU-3 INPUT 80 MBH OUTPUT 64.8 MBH", None), Chunk("b", "p2", "RTU-3 100 MBH", None)]
    # The schedule row carries two MBH values after the tag: neither is taken.
    assert rfi_checks.tag_value_conflicts(pages, chunks)[0] == []


def test_a_fraction_rating_is_compared_by_value():
    pages = [Page("p1", "doc", 1, 1, "M0.02"), Page("p2", "doc", 2, 2, "E0.05")]
    chunks = [Chunk("a", "p1", "CF-2 2 HP", None), Chunk("b", "p2", "CF-2 2-1/2 HP", None)]
    (f,) = rfi_checks.tag_value_conflicts(pages, chunks)[0]
    assert f.confidence == "medium" and "2 HP on M0.02" in f.question and "2-1/2 HP on E0.05" in f.question
    chunks[1] = Chunk("b", "p2", "CF-2 2.0 HP", None)
    assert rfi_checks.tag_value_conflicts(pages, chunks)[0] == []


@pytest.mark.parametrize(
    "text",
    [
        'RTU-3 3/4"ø G',  # a pipe size is not a rating
        "RTU 3 100 MBH",  # no hyphen: not a tag
        "RTU-3.1 100 MBH",  # a sub-tag
        "SEE 1/RTU-3 100 MBH",  # part of a reference
        "RTU-3 SET @ 100 MBH",  # the setting of the valve beside it
        '4" G TO RTU-3\n4" G (100 MBH)',  # the load on the pipe beside it (7528's storm pipes, "4\" ST (125GPM)")
        '4"RTU-3 (100 MBH)',  # a fitting of its pipe size
    ],
)
def test_look_alikes_are_not_tag_ratings(text):
    assert [r for r in rfi_checks.tag_ratings(text) if r[0] == "RTU-3" and r[1] == "MBH"] == []


def test_a_reference_must_be_numbered_like_the_sets_sheets_of_its_prefix():
    """JETRIGHT: "MECHANICAL DRAWING E2" on A4.01, in a set whose electrical
    sheets are E2.01, E2.02 — accepted only because the cover sheet is T1."""
    pages = [page("p1", "T1"), page("p2", "E2.01"), page("p3", "E2.02"), page("p4", "A4.01")]
    chunks = [index(sheets=("T1", "E2.01", "E2.02", "A4.01", "A4.02")),
              chunk("c", "p4", "SEE MECHANICAL DRAWING E2 FOR DUCT")]
    assert dangling_references(pages, chunks)[0] == []


# --- a bare open-item cell is named by its table --------------------------------


FIRE_TABLE = (
    "IBC CH 7\n"
    "F I R E    R E S I S T A N C E  -  W A L L S    &    P A R T I T I O N S\n"
    "RATING\nACHIEVED BY\nSHAFT ENCLOSURES\n1 HR\nTBD\nN/A\nFIRE WALLS\n2 HR\nTBD\nN/A\n"
)


def test_a_bare_tbd_cell_is_named_by_its_table_and_counted():
    # G2.01: the "ACHIEVED BY" column of a fire-resistance table reads TBD on
    # every row. "Open item on G2.01: "TBD"" told a reader nothing.
    findings, _ = rfi_checks.open_item_notes([page("p1", "G2.01")], [chunk("c1", "p1", FIRE_TABLE)])
    assert len(findings) == 1
    f = findings[0]
    assert "FIRE RESISTANCE - WALLS & PARTITIONS" in f.subject and "(2 entries)" in f.subject
    assert f.facts["entries"] == 2 and f.facts["table"] == "FIRE RESISTANCE - WALLS & PARTITIONS"
    assert "2 entries reading only \"TBD\"" in f.question


def test_bare_tbd_cells_in_two_tables_are_two_findings():
    other = "DOOR HARDWARE SCHEDULE\nSET\nTBD\n"
    findings, _ = rfi_checks.open_item_notes(
        [page("p1", "G2.01"), page("p2", "A6.01")],
        [chunk("c1", "p1", FIRE_TABLE), chunk("c2", "p2", other)],
    )
    assert sorted(f.facts.get("table") for f in findings) == ["DOOR HARDWARE SCHEDULE", "FIRE RESISTANCE - WALLS & PARTITIONS"]


def test_a_note_with_words_keeps_its_own_wording():
    findings, _ = rfi_checks.open_item_notes([page("p1", "A8.01")], [chunk("c1", "p1", "NOTES\nGROUT TYPE: TBD\n")])
    assert findings[0].subject == 'Open item on A8.01: "GROUT TYPE: TBD"'
    assert "table" not in findings[0].facts


def test_a_bare_cell_with_no_heading_stays_bare():
    findings, _ = rfi_checks.open_item_notes([page("p1", "A8.01")], [chunk("c1", "p1", "1 HR\nTBD\nN/A\n")])
    assert findings[0].subject == 'Open item on A8.01: "TBD"'


def test_evidence_names_the_printed_words_for_pinpointing():
    findings, _ = rfi_checks.open_item_notes([page("p1", "A8.01")], [chunk("c1", "p1", "GROUT TYPE: TBD\n")])
    assert findings[0].evidence[0]["_term"] == "TBD"



# --- OCR-read text and illegible pictures ----------------------------------------

COARSE = {"b": [246.0, 256.0, 1050.0, 750.0], "dpi": 66.6, "lines": 175, "readable": 42, "illegible": True}


def test_a_schedule_picture_too_coarse_to_read_asks_for_a_legible_copy():
    # E0.05: seven panel schedules pasted at ~67 DPI. Nothing is guessed off
    # them; the question is the one a reviewer asks.
    e005 = Page("p9", "doc-1", 94, 94, "E0.05", illegible_pictures=(COARSE, dict(COARSE, b=[275, 1351, 1040, 1861])))
    [f] = rfi_checks.illegible_schedules([e005, page("p1", "S-101")])
    assert f.check_type == "illegible_schedule" and f.confidence == "medium"
    assert f.subject == "E0.05: 2 schedules pasted as pictures too coarse to read"
    assert "about 67 DPI" in f.question and "legible" in f.question
    assert len(f.evidence) == 2 and f.evidence[0]["bbox"] == {"x": 246.0, "y": 256.0, "width": 804.0, "height": 494.0}
    assert "42 of 175" in f.evidence[0]["quote"]
    # One sheet, one finding, stable across scans.
    assert f.fingerprint == rfi_checks.illegible_schedules([e005])[0].fingerprint


def test_a_finding_read_by_ocr_is_capped_and_says_so():
    ocr_chunk = Chunk("c1", "p1", "NOTES\nGROUT TYPE: TBD\n", {"x": 0, "y": 0, "width": 9, "height": 9}, (), ocr=True)
    [f] = rfi_checks.open_item_notes([page("p1", "M0.02")], [ocr_chunk])[0]
    assert f.evidence[0]["source"] == "ocr"
    rfi_checks.mark_ocr(f)
    assert f.confidence == "medium"
    assert f.facts["readByOcr"] == ["M0.02"]
    assert "read by OCR" in f.question


def test_text_layer_findings_are_not_touched_by_the_ocr_rule():
    [f] = rfi_checks.open_item_notes([page("p1", "A8.01")], [chunk("c1", "p1", "GROUT TYPE: TBD\n")])[0]
    rfi_checks.mark_ocr(f)
    assert f.confidence == "high" and "readByOcr" not in f.facts and "source" not in f.evidence[0]


def test_ocr_context_caps_only_where_context_decides():
    # "No row for PC4" rests on the schedule: read by OCR, it may have missed
    # the row, so the finding is capped. A tag conflict's context does not
    # decide it.
    def finding(check):
        return Finding(check, "fp", "high", "s", "q",
                       [{"sheetNumber": "S-101", "role": "finding"},
                        {"sheetNumber": "S-501", "role": "context", "source": "ocr"}])
    mark, tag = finding("unscheduled_mark"), finding("tag_value_conflict")
    rfi_checks.mark_ocr(mark)
    rfi_checks.mark_ocr(tag)
    assert mark.confidence == "medium" and mark.facts["readByOcr"] == ["S-501"]
    assert tag.confidence == "high"


def _ocr(cid, pid, text, identifiers=()):
    return Chunk(cid, pid, text, {"x": 1, "y": 2, "width": 3, "height": 4}, tuple(identifiers), ocr=True)


def test_ocr_text_never_names_a_missing_sheet():
    # JETRIGHT: "FP0.O1" (a letter O for a zero) and "1/16 in" read "l/i6".
    pages = [page("p1", "S-101"), page("p2", "S-102")]
    chunks = [index("p1", sheets=("S-101", "S-102")), _ocr("o1", "p2", "SEE DETAILS ON SHEET S-109")]
    findings, notes = dangling_references(pages, chunks)
    assert findings == []
    assert any("read only from text drawn as lines" in n for n in notes)


def test_an_ocr_read_mark_on_a_plan_is_never_unscheduled_but_an_ocr_schedule_suppresses():
    pages = [page("p1", "S-101"), page("p2", "S-102")]
    schedule = chunk("sch", "p1", "PILE CAP SCHEDULE\nPC1\nPC2\nPC3", ["PC1", "PC2", "PC3"])
    misread = _ocr("o1", "p2", "PC8 AT 4/B", ["PC8"])
    assert unscheduled_marks(pages, [schedule, misread])[0] == []
    # A row only OCR could read still counts as scheduled.
    ocr_row = _ocr("o2", "p1", "PC4 24x24", ["PC4"])
    plan = chunk("pl", "p2", "PC4 AT 4/B", ["PC4"])
    assert unscheduled_marks(pages, [schedule, ocr_row, plan])[0] == []


def test_three_digit_sheet_numbers_are_sheet_numbers():
    """UT Law numbers its sheets S2.105, S0.302: two digits after the dot was
    the old limit, and every one of them was invisible to the index and to
    references ("SEE S2.106" read nothing)."""
    assert sorted(t for t, _, _ in rfi_checks.sheet_references("SEE S2.106; 4/S5.101")) == ["S2.106", "S5.101"]
    listed = rfi_checks.sheet_index(
        [page("i", "S0.000")],
        [chunk("idx", "i", "SHEET LIST\n" + "\n".join(f"| S2.10{n} | Forming Plan |" for n in range(2, 8)))])
    assert listed == {f"S210{n}" for n in range(2, 8)}


def test_a_cover_sheet_title_is_not_a_reference():
    """The UT Law index lists "COVER SHEET L000" — the landscape cover sheet's
    name and number, not a pointer to a missing sheet."""
    assert rfi_checks.sheet_references("COVER SHEET L000") == []
    assert rfi_checks.sheet_references("TITLE SHEET G001") == []
    assert [t for t, _, _ in rfi_checks.sheet_references("SEE SHEET L000")] == ["L000"]


def test_listing_numbers_and_sizes_are_not_marks():
    """UT Law: UL designs (D900 Series, Design Nos. L501, ULC Design W415, W400
    Series), ASTM standards (C578) and a steel angle (L2 1/4X2 1/4X1/4) were
    each reported as a mark missing from a schedule."""
    for text, mark in (("INDIVIDUAL D900 SERIES DESIGNS IN THE UL FIRE RESISTANCE DIRECTORY", "D900"),
                       ("ELIGIBLE FOR USE IN DESIGN NOS. L501, G512 OR U305", "L501"),
                       ("ULC DESIGN W415)", "W415"),
                       ("U300, U400, V400 OR W400 SERIES WALL", "V400"),
                       ("CONFORMING TO ASTM C578, TABLE 1", "C578")):
        i = text.index(mark)
        assert rfi_checks.in_listing(text, i, i + len(mark)), text
    for text, mark in (("PC4 AT GRID 7/D", "PC4"), ("SEE DOOR D900 IN PLAN", "D900")):
        i = text.index(mark)
        assert not rfi_checks.in_listing(text, i, i + len(mark)), text
    assert rfi_checks._FASTENER_AFTER.match(" 1/4X2 1/4X1/4 W/ 1/2\"")
    assert not rfi_checks._FASTENER_AFTER.match(" AT GRID 7/D")


def test_a_catalogue_part_or_a_steel_grade_is_not_a_mark():
    """Leland: S7.00's "SIMPSON A34" angle against S0.11's EPOXY ANCHOR SCHEDULE,
    whose only A tokens are the steel grades in "FROM EITHER A307 OR A36 STEEL"
    and "ASTM A615" — dismissed by the client's team as not marks at all."""
    pages = [page("s", "S0.11"), page("p", "S7.00")]
    chunks = [
        chunk("sch", "s", "EPOXY ANCHOR SCHEDULE\nRODS FROM EITHER A307 OR A36 STEEL.\nREINFORCING ASTM A615.",
              ["A307", "A36", "A615"]),
        chunk("pl", "p", "SIMPSON A34\n6'-0\" OC W/ A34\nSIMPSON A35", ["A34", "A35"]),
    ]
    assert unscheduled_marks(pages, chunks)[0] == []
    assert rfi_checks.catalogue_ids([c.text for c in chunks]) == {"A34", "A35", "A307", "A36", "A615"}
    # A real anchor schedule beside a real unscheduled anchor is still a finding.
    chunks = [
        chunk("sch", "s", "ANCHOR SCHEDULE\nA1 1/2\" DIA\nA2 5/8\" DIA", ["A1", "A2"]),
        chunk("pl", "p", "A3 AT GRID 4/B, SIMPSON A34", ["A3", "A34"]),
        chunk("pl2", "p", "A3 AT GRID 5/B", ["A3"]),
    ]
    assert [f.facts["mark"] for f in unscheduled_marks(pages, chunks)[0]] == ["A3"]


def test_the_sheet_index_is_never_a_schedule():
    """UT Law's index lists "A1.26 STOREFRONT SCHEDULE" beside "UNIT PLAN &
    ELEV. - S1-S2A"; read as a schedule it made the unit type S1A on the
    floor plans a storefront missing from its schedule."""
    pages = [page("i", "A1.00"), page("a", "A3.01"), page("b", "A3.02")]
    listing = "INDEX TO DRAWINGS\n" + "\n".join(
        f"{n}\n{t}" for n, t in (("A1.26", "STOREFRONT SCHEDULE"), ("A2.01", "UNIT PLAN & ELEV. - S1-S2A"),
                                  ("A2.02", "UNIT PLAN & ELEV. - S3-S4A"), ("A3.01", "BUILDING PLAN"),
                                  ("A3.02", "BUILDING PLAN")))
    chunks = [chunk("idx", "i", listing, ["A126", "A201", "A202", "A301", "A302", "S1", "S2A", "S3", "S4A"]),
              chunk("p1", "a", "UNIT S1A", ["S1A"]), chunk("p2", "b", "UNIT S1A", ["S1A"])]
    assert unscheduled_marks(pages, chunks)[0] == []


def test_an_item_settled_by_field_testing_or_a_given_rule_is_not_open():
    """UT Law A1.02 and A1.09: decided by a test on site, or by the rule the
    note itself states — neither is a question for the designer."""
    pages = [page("p1", "A1.02"), page("p2", "A1.09"), page("p3", "S-101")]
    chunks = [
        chunk("a", "p1", "CONDUIT FOR ERRC SYSTEMS TO BE INSTALLED BY CONTRACTOR ON DAY ONE. TO BE CONFIRMED "
                         "AT LATER DATE BY FIELD TESTING IF FULL ERRC SYSTEM IS REQUIRED."),
        chunk("b", "p2", "Width to be determined on the basis of protection thickness and column size."),
        chunk("c", "p3", "PILE TIP ELEVATION TO BE DETERMINED."),
        # State Center S001
        chunk("e", "p2", "EXTENTS ON THE\nSITE ARE UNKNOWN, BUT ARE TO BE DETERMINED DURING SPECIAL INSPECTIONS."),
        # VA San Diego SJ531
        chunk("d", "p1", "OVERSTRENGTH FACTORS TO BE DETERMINED AT THE GREATER OF 2x DESIGN STORY DRIFT AND 2%"),
    ]
    found, notes = rfi_checks.open_item_notes(pages, chunks)
    assert [f.evidence[0]["sheetNumber"] for f in found] == ["S-101"]
    assert any("on the basis of" in n for n in notes)


def test_determined_by_what_decides_it_is_not_open_but_by_a_designer_is():
    """Bartillon's Halton sheet: the size follows from the motor, read on the next line."""
    pages = [page("p1", "M-501"), page("p2", "S-101"), page("p3", "S-102")]
    chunks = [
        chunk("a", "p1", "VFD PHYSICAL DIMENSIONS TO BE DETERMINED BY\nMOTOR HORSEPOWER AND VOLTAGE.\nVFD TO BE MOUNTED."),
        chunk("b", "p2", "BEAM SIZE TO BE DETERMINED BY STRUCTURAL ENGINEER."),
        chunk("c", "p3", "OPENING LOCATION TO BE DETERMINED BY\nARCHITECT."),
        chunk("d", "p1", "SEEDING LIMITS - TO BE DETERMINED\nBY GRADING AND CONSTRUCTION ACTIVITIES"),  # Solon L101
    ]
    found, _ = rfi_checks.open_item_notes(pages, chunks)
    assert sorted(f.evidence[0]["sheetNumber"] for f in found) == ["S-101", "S-102"]


def test_a_mark_that_is_a_grid_line_name_is_not_a_schedule_mark():
    from rfi_grid import GridSystem

    grids = [GridSystem("p1", "black 36pt", {"A7": 10.0, "A8": 20.0}, {"BA": 5.0})]
    mark = Finding("unscheduled_mark", "fp-a8", "high", "Kicker brace angle mark A8 missing", "q", [], facts={"mark": "A8"})
    real = Finding("unscheduled_mark", "fp-pc4", "high", "PC4 missing", "q", [], facts={"mark": "PC4"})
    other = Finding("open_item_note", "fp-tbd", "high", "TBD", "q", [])
    kept, dropped = rfi_checks.without_grid_names([mark, real, other], grids)
    assert [f.fingerprint for f in kept] == ["fp-pc4", "fp-tbd"] and dropped == {"A8"}


def test_a_room_number_or_a_detail_callout_is_not_a_mark():
    text = "ELEV. 1 100-EL1 UNIT B8.1  B6/A2.75 D6/A2.75 XS4  ELEVATION EL1 SEE SCHEDULE"
    room = text.index("EL1")
    assert rfi_checks.part_of_other_label(text, room, room + 3)          # 100-EL1
    detail = text.index("D6")
    assert rfi_checks.part_of_other_label(text, detail, detail + 2)      # D6/A2.75
    bare = text.rindex("EL1")
    assert not rfi_checks.part_of_other_label(text, bare, bare + 3)      # a real mark


def test_a_mark_the_project_uses_as_a_detail_number_is_not_a_mark():
    # Leland's architect numbers drawings by sheet zone (A1..E6): "D6" was a
    # door missing from the door schedule on forty sheets.
    door = "DOOR SCHEDULE\nMARK TYPE\nD1 HM\nD2 HM\nD3 WD"

    def project(plan_text):
        pages = [page("p1", "A-101"), page("p5", "A-601")]
        return pages, [chunk("sched", "p5", door, ("D1", "D2", "D3")), chunk("plan", "p1", plan_text, ("D4",))]

    assert [f.facts["mark"] for f in unscheduled_marks(*project("D4 AT CORRIDOR 104"))[0]] == ["D4"]
    assert unscheduled_marks(*project("D4 AT CORRIDOR 104. SECTION D4/A3.11"))[0] == []
    assert unscheduled_marks(*project("D4 AT CORRIDOR 104. A2.87 D4 TYP"))[0] == []
    assert rfi_checks.detail_ids(["D6/A3.11", "A2.87 D6", "D6 A2.91 ____", "F6.0 AT S2.01"]) == {"D6"}
    assert rfi_checks.detail_ids([" 3/4\" = 1'-0\"\nC8 SECTION\nW18", "C4 SECTION", "C4\nHSS6X6"]) == {"C8"}
    # Ops numbers its sheets without a dot: "E3" and "C1" stacked over "A503" are details of A503.
    pages, chunks = project("D4\nC1\nA-601\n3'-0\"")
    assert unscheduled_marks(pages, chunks)[0] == []


def test_a_schedule_named_after_see_on_the_line_before_is_a_pointer():
    assert rfi_checks.schedule_titles("ROLL UP GARAGE DOOR, SEE\nDOOR SCHEDULE") == []
    assert rfi_checks.schedule_titles("NOTES\nDOOR SCHEDULE\nD1 HM") == ["DOOR SCHEDULE"]


def test_a_mark_after_see_is_a_reference_not_a_use():
    pages, chunks = mark_project([("p1", "KICKER -SEE PC4", ["PC4"])])
    assert unscheduled_marks(pages, chunks)[0] == []
    assert rfi_checks.referenced("KICKER -SEE S1.3-6", len("KICKER -SEE "))
    assert not rfi_checks.referenced("PC4 AT 7/D", 0)


def test_a_cut_off_sheet_number_is_not_a_mark():
    pages, chunks = mark_project([("p1", "WIND LOADS ON PC4.0", ["PC40"])], schedule_ids=("PC1", "PC2", "PC3"))
    pages.append(page("p9", "PC4.01"))
    assert unscheduled_marks(pages, chunks)[0] == []


def test_a_mark_that_is_the_start_of_a_sheet_number_is_not_a_mark():
    # Victaulic FP0-1 lists its sheets; "FP3-1" there is a sheet, not fire pump FP3.
    pages, chunks = mark_project([("p1", "SEE SHEET INDEX: FP2-1 FP3-1", ["PC4"]), ("p2", "PC4-1", ["PC4"])])
    pages.append(page("p9", "PC4-1"))
    assert unscheduled_marks(pages, chunks)[0] == []
    # A mark standing alone beside it is still a mark.
    pages, chunks = mark_project([("p1", "PC4-1", ["PC4"]), ("p2", "PC4 AT 7/D", ["PC4"])])
    pages.append(page("p9", "PC4-1"))
    assert [f.facts["mark"] for f in unscheduled_marks(pages, chunks)[0]] == ["PC4"]


def test_rows_under_a_sheet_sized_block_are_not_its_schedule():
    """Leland S0.12: KICKER BRACE ANGLE SCHEDULE sits in a 2,724 x 649pt block
    and lists lengths, no marks. Blocks "under" it took in the general notes
    (ASTM A325) and an embed plate table (PLATE "A1", "A2"), so A8 on S5.31
    was "missing from the kicker brace angle schedule". A compact heading
    still gathers its rows (JETRIGHT, above)."""
    pages = [
        Page("p12", "doc", 12, 12, "S0.12", discipline="structural"),
        Page("p31", "doc", 31, 31, "S5.31", discipline="structural"),
    ]
    heading = Chunk("h", "p12", "KICKER BRACE ANGLE SCHEDULE\nMAX 'L'\n2'-0\"\nL2X2X3/16\n",
                    {"x": 648, "y": 70, "width": 2724, "height": 649})
    plates = Chunk("e", "p12", 'PLATE "A1"\nPLATE "A2"\nBOLTS: ASTM A325\n',
                   {"x": 1314, "y": 700, "width": 400, "height": 200}, ("A1", "A2", "A325"))
    plan = Chunk("plan", "p31", "A8", {"x": 10, "y": 10, "width": 50, "height": 50}, ("A8",))
    assert unscheduled_marks(pages, [heading, plates, plan])[0] == []
    compact = Chunk("h", "p12", "KICKER BRACE ANGLE SCHEDULE\n", {"x": 1300, "y": 600, "width": 300, "height": 12})
    assert [f.facts["mark"] for f in unscheduled_marks(pages, [compact, plates, plan])[0]] == ["A8"]


def test_an_eccentric_or_sloped_column_of_a_scheduled_mark_is_not_missing():
    """UT Law's plan notes: C-X.E steps within its height, C-X.S slopes — both
    are the scheduled column C-X."""
    pages = [Page("p1", "d", 1, 1, "S0.01"), Page("p2", "d", 2, 2, "S2.01")]
    schedule = Chunk("cs", "p1", "COLUMN SCHEDULE\nC-15 24x24\nC-16 24x24", {"x": 0, "y": 0, "width": 100, "height": 40}, ("C15", "C16"))
    plan = Chunk("cp", "p2", "COLUMN C-15.E AT GRID A/1, C-16.S", {"x": 0, "y": 0, "width": 100, "height": 40}, ("C15E", "C16S"))
    assert unscheduled_marks(pages, [schedule, plan])[0] == []


def test_a_mark_named_after_grid_is_an_intersection_not_a_mark():
    assert rfi_checks.part_of_other_label("AT GRID C3 SEE", 8, 10)
    assert rfi_checks.part_of_other_label("GRID LINE C3", 10, 12)
    assert not rfi_checks.part_of_other_label("COLUMN C3", 7, 9)


def test_input_and_output_ratings_on_two_sheets_are_two_quantities():
    pages = [Page("m1", "d", 3, 3, "M1.01"), Page("m2", "d", 4, 4, "M2.01")]
    chunks = [Chunk("a", "m1", "RTU-3 HEATING INPUT 100 MBH", None), Chunk("b", "m2", "RTU-3 HEATING OUTPUT 80 MBH", None)]
    assert rfi_checks.tag_value_conflicts(pages, chunks)[0] == []
    # ...but the same quantity disagreeing is still a conflict
    chunks = [Chunk("a", "m1", "RTU-3 INPUT 100 MBH", None), Chunk("b", "m2", "RTU-3 INPUT 80 MBH", None)]
    assert len(rfi_checks.tag_value_conflicts(pages, chunks)[0]) == 1


def test_an_abbreviation_legend_row_is_not_an_open_item():
    pages = [Page("g1", "d", 1, 1, "G0.01")]
    legend = Chunk("c1", "g1", "ABBREVIATIONS\nTBD = TO BE DETERMINED\nTYP = TYPICAL", None)
    assert open_item_notes(pages, [legend])[0] == []
    real = Chunk("c2", "g1", "BEAM SIZE TBD", None)
    assert len(open_item_notes(pages, [real])[0]) == 1
    # A step before the work is the installer's (Cooper ISD T001); the architect still owes the second one.
    step = "ALL HEIGHTS ARE TO BE CONFIRMED WITH THE PROJECT'S\nARCHITECT PRIOR TO ROUGH-IN."
    assert open_item_notes(pages, [Chunk("c3", "g1", step, None)])[0] == []
    assert open_item_notes(pages, [Chunk("c4", "g1", "LEDGE HEIGHT TO BE CONFIRMED WITH ARCHITECT.", None)])[0]


@pytest.mark.parametrize("text", ["UL U419 ASSEMBLY", "AWS D11 WELDING", "16 GA. STUD"])
def test_listings_and_gauges_after_a_standard_are_not_marks(text):
    import re as _re
    m = _re.search(r"\b([A-Z]\d{2,4}|\d{2})\b", text)
    before, after = text[: m.start()], text[m.end():]
    assert rfi_checks._LISTING_BEFORE.search(before) or rfi_checks._FASTENER_AFTER.match(after)


# --- noise from the second round of bid sets ----------------------------------


def test_an_existing_mark_is_not_missing_from_a_schedule_of_new_work():
    # Warner Park: P-8 (E) on four plans, a pump schedule of new pumps.
    pages, chunks = mark_project([("p1", "PC4 (E) AT 7/D", ["PC4"]), ("p2", "PC-4 AT 9/D", ["PC4"])])
    assert unscheduled_marks(pages, chunks)[0] == []
    pages, chunks = mark_project([("p1", "(E) PC4\n(4'-6\"x3'-0\")", ["PC4"])])  # 8595 S101N
    assert unscheduled_marks(pages, chunks)[0] == []
    pages, chunks = mark_project([("p1", "(E)\nPC4", ["PC4"])])  # the line above is another symbol's
    assert len(unscheduled_marks(pages, chunks)[0]) == 1
    pages, chunks = mark_project([("p1", "P26-48L-G2-PC4-UNV-DD", ["PC4"])])  # a catalogue number's field
    assert unscheduled_marks(pages, chunks)[0] == []
    pages, chunks = mark_project([("p1", "PC4 EXTENDS TO 7/D", ["PC4"])])
    assert [f.facts["mark"] for f in unscheduled_marks(pages, chunks)[0]] == ["PC4"]


def test_a_schedule_row_listing_a_range_lists_every_mark_in_it():
    # Warner Park M800: "CH-1 THRU CH-4" is one row for four chillers.
    pages = [page("p1", "S-101"), page("p5", "S-501")]
    sched = chunk("sched", "p5", "PILE CAP SCHEDULE\nPC1 THRU PC4  4'-0\" SQ\nPC9  6'-0\" SQ", ("PC1", "PC4", "PC9"))
    plan = chunk("plan", "p1", "PC3 AT 7/D\nPC6 AT 9/D", ("PC3", "PC6"))
    assert [f.facts["mark"] for f in unscheduled_marks(pages, [sched, plan])[0]] == ["PC6"]


def test_a_type_label_with_a_value_per_room_is_not_a_conflict():
    pages, _ = three_sheets("", "", "")
    # DL-1 at two airflows in two rooms on ONE sheet: a type, not one unit.
    chunks = [Chunk("a", "p1", "DL-1 225 CFM\nDL-1 220 CFM", None), Chunk("b", "p2", "DL-1 230 CFM", None)]
    assert rfi_checks.tag_value_conflicts(pages, chunks)[0] == []
    # A grille printed with its neck size is a type too, whatever its sheets say.
    chunks = [Chunk("a", "p1", 'TG-1 12"Ø (E) 285 CFM', None), Chunk("b", "p2", "TG-1 400 CFM", None)]
    assert rfi_checks.tag_value_conflicts(pages, chunks)[0] == []
    chunks = [Chunk("a", "p1", "TG-1 14/8 285 CFM", None), Chunk("b", "p2", "TG-1 400 CFM", None)]
    assert rfi_checks.tag_value_conflicts(pages, chunks)[0] == []


@pytest.mark.parametrize("text", ["8'-0\" HIGH, COLOR TBD", "CUSTOM COLOR - TBD", "COLOR: TBD",
                                  "FINAL FIXTURE COLOR SELECTIONS TO BE CONFIRMED WITH ARCHITECT.",
                                  "TYPE 4 DISTRIBUTION, TBD\nFINISH, INTEGRAL MOTION SENSOR"])
def test_a_colour_left_open_is_picked_from_samples(text):
    findings, notes = open_item_notes([page("p1", "A-633")], [chunk("c1", "p1", text)])
    assert findings == [] and any("colour chosen from samples" in n for n in notes)


def test_a_floor_finish_left_open_is_still_asked():
    for text in ("CONCRETE FLOOR FINISH TBD", "FLOOD LIGHT, TBD DISTRIBUTION, TBD FINISH.", "TBD FINISH FLOOR ELEVATION"):
        assert len(open_item_notes([page("p1", "A-633")], [chunk("c1", "p1", text)])[0]) == 1


def test_an_abbreviation_list_split_over_two_lines_is_not_an_open_item():
    text = "DWL\nDOWEL\nTBD\nTO BE DETERMINED\nTHK\nTHICK\nSLAB EDGE TBD"
    assert [f.facts["note"] for f in open_item_notes([page("p1", "A-001")], [chunk("c1", "p1", text)])[0]] == ["SLAB EDGE TBD"]


def test_tbc_the_set_defines_as_a_name_is_not_an_open_item():
    pages = [page("p1", "T-001"), page("p2", "T-002")]
    chunks = [chunk("c1", "p1", "TELECOMMUNICATIONS BONDING CONDUCTOR (TBC) FROM THE PBB"),
              chunk("c2", "p2", "SIZING OF THE TBB/BCC/TBC\nSLAB EDGE TBD")]
    assert [f.facts["note"] for f in open_item_notes(pages, chunks)[0]] == ["SLAB EDGE TBD"]


def test_a_letter_that_grows_when_uppercased_does_not_move_the_quote():
    text = "symbols shall be reﬂective\nsign face, color tbd\nclear raster bead Grade 2 Braille"
    starts = [s for s, *_ in rfi_checks.open_items(text)]
    assert [text[s:s + 3] for s in starts] == ["tbd"]


def test_a_tables_own_title_beats_the_title_block_text_above_it():
    text = "@COPYRIGHT ANY UNAUTHORIZED USE IS PROHIBITED\nMATERIALS LEGEND\nCR-1\nTBD"
    (f,) = open_item_notes([page("p1", "A-633")], [chunk("c1", "p1", text)])[0]
    assert f.facts["table"] == "MATERIALS LEGEND"


# --- a schedule none of whose marks is called out ---------------------------------

def _bp_project(plan_text: str, *, landscape: str = "BP 1 BACKFLOW PREVENTER"):
    from dataclasses import replace

    pages = [replace(page("p1", "S0.02"), discipline="structural"), replace(page("p2", "S1.1A"), discipline="structural"),
             replace(page("p3", "L100"), discipline="landscape")]
    chunks = [
        chunk("bp", "p1", "BASE PLATE SCHEDULE\nMARK ANCHOR RODS\nBP1 (4) 3/4\" DIA\nBP2 (4) 3/4\" DIA\nBP3 (4) 3/4\" DIA",
              ["BP1", "BP2", "BP3"]),
        chunk("pier", "p1", "CONCRETE PIER SCHEDULE\nMARK SIZE\nP1 24\" x 24\"\nP2 18\" x 18\"", ["P1", "P2"]),
        chunk("plan", "p2", plan_text, ["P1", "P2"]),
        chunk("land", "p3", landscape),
    ]
    return pages, chunks


def test_a_schedule_whose_marks_no_drawing_calls_out_is_raised():
    # 9358 S0.02: BP1-BP5 scheduled; the plans call out piers and footings and never a base plate.
    found, _ = rfi_checks.schedules_never_used(*_bp_project("P1 P2 P1"))
    assert [(f.facts["family"], f.facts["scheduledMarks"]) for f in found] == [("BP", ["BP1", "BP2", "BP3"])]
    assert found[0].evidence[0]["sheetNumber"] == "S0.02"


@pytest.mark.parametrize("callout", ["BP1", "BP-2", "BP(3)", "BP (2)"])
def test_a_schedule_called_out_anywhere_in_its_discipline_is_not_raised(callout):
    assert rfi_checks.schedules_never_used(*_bp_project(f"P1 P2 {callout}"))[0] == []


def test_a_schedule_alone_on_its_sheet_is_raised_when_its_discipline_calls_out_others():
    # 9361 S3003-1 lists one thickened slab, TS20, and no plan prints TS20.
    pages, chunks = _bp_project("P1 P2 P1")
    from dataclasses import replace
    pages.append(replace(page("p4", "S3.03"), discipline="structural"))
    chunks = [c for c in chunks if c.id != "bp"] + [
        chunk("ts", "p4", "THICKENED SLAB SCHEDULE\nMARK\nSIZE\nTS20\n2'-0\" x 1'-0\"", ["TS20"])]
    [f] = rfi_checks.schedules_never_used(pages, chunks)[0]
    assert f.facts["scheduledMarks"] == ["TS20"] and "calls it out, so" in f.question
    pages[-1] = replace(pages[-1], discipline="civil")  # no civil tag is readable
    assert rfi_checks.schedules_never_used(pages, chunks)[0] == []


def test_the_absence_is_trusted_only_when_the_sheets_other_schedules_are_called_out():
    # The plans print no pier mark either: their tags may not be text at all.
    assert rfi_checks.schedules_never_used(*_bp_project("FOUNDATION PLAN"))[0] == []


def test_a_series_of_sheets_is_not_a_missing_sheet():
    """9361: "REFER TO S0000 SERIES SHEETS FOR GENERAL NOTES" names a run of sheets."""
    for said in ("REFER TO S-501 SERIES SHEETS FOR NOTES", "REFER TO S-501 SHEETS FOR SENSOR LOCATIONS"):  # 8595 M200
        assert dangling_references(SET, [chunk("c1", "p1", said), index()])[0] == []
    assert dangling_references(SET, [chunk("c1", "p1", "ICC-500 RATED DOOR, REF. S500s"), index()])[0] == []  # Cooper ISD A401
    assert dangling_references(SET, [chunk("c1", "p1", "REFER TO SHEET S-501 FOR NOTES"), index()])[0]


def test_a_sheet_of_another_numbered_package_is_low():
    """9361 numbers its phase-1 sheets A1000-1; "SEE SHEET A0010-2" points into phase 2."""
    # As that scan stored them: zone sheets lose the package digit ("A1000-A").
    pages = [page("p1", "A1000-1"), page("p2", "A1000-A"), page("p3", "A1001-B"), page("p4", "A3203")]
    idx = index(sheets=("G0000-1", "A1000-1", "A1000-A", "A1001-B", "A1003-A", "S1000-1"))
    other, _ = dangling_references(pages, [chunk("c1", "p2", "REFER TO SHEET A0010-2 FOR TYPES"), idx])
    same, _ = dangling_references(pages, [chunk("c1", "p2", "REFER TO SHEET A1009-A-1 FOR TYPES"), idx])
    assert [f.confidence for f in other] == ["low"]
    assert [f.confidence for f in same] == ["high"]


def test_an_old_sheet_number_is_a_missing_sheet():
    """9361's details say "PER 15/S410" in a set numbered S4000-1: an old number, not a mark."""
    sheets = ("S0001", "S0010", "S1000-1", "S1001-1", "S4000-1", "S4001-1")
    pages = [page(f"p{i}", sh, region=f"SHEET NO. {sh}") for i, sh in enumerate(sheets, 1)]
    idx = index(sheets=sheets)
    def found(text):
        return [(f.facts["missingSheet"], f.confidence) for f in dangling_references(pages, [chunk("c1", "p3", text), idx])[0]]
    assert found("PROVIDE EMBED PER 15/S410.") == [("S410", "medium")]
    # "S400" is not hidden by the title block's "S4000-1".
    assert found("SEE S400 FOR EMBEDS.") == [("S400", "medium")]
    # A sheet listed after a pointed one is pointed at too.
    assert found("REFER TO TYPICAL DETAILS ON S400 AND S401 FOR EMBEDS.") == [("S400", "medium"), ("S401", "medium")]
    # The same sheet written with a zero dropped is that sheet; a run of sheets is not one sheet.
    assert found("REFER TO LOADING PLANS ON SHEET S010.") == []
    assert found("REFER TO S400x-1 SERIES FOR SCHEDULES.") == []
    # Too short for a sheet of this set: a mark, as before.
    assert found("SEE 5/S41 AND 2/C3") == []


def test_a_sheet_named_second_in_a_list_is_not_a_mark():
    """VIEW Academy AD111: "Refer to sheets AD111 and A112" read as an appliance A112 with no schedule row."""
    assert rfi_checks.referenced("REFER TO SHEETS AD111 AND A112 FOR", len("REFER TO SHEETS AD111 AND "))
    assert not rfi_checks.referenced("PC3 AND PC4 AT GRID", len("PC3 AND "))


def test_a_legend_sample_mark_is_not_a_missing_mark():
    """9361's foundation legend: "ISOLATED FOOTING MARK, REFER TO … SCHEDULE" beside a sample F30."""
    legend = ("PILE CAP MARK, REFER TO PILE CAP SCHEDULE TOP OF CAP ELEVATION LEDGE LINE "
              "WALL FOOTING MARK, REFER TO WALL FOOTING SCHEDULE 96'-0'' W20 96'-0'' PC4 99'-4''")
    pages, chunks = mark_project([("p1", legend, ["PC4"])])
    assert unscheduled_marks(pages, chunks)[0] == []
    pages, chunks = mark_project([("p1", "96'-0'' PC4 99'-4''", ["PC4"])])
    assert len(unscheduled_marks(pages, chunks)[0]) == 1


def test_an_exposure_class_is_not_a_mark():
    """ACI exposure classes ("F0, S0, W0, AND C0") are not column C0."""
    pages = SET + [page("p5", "S-201")]
    chunks = [chunk("s", "p5", "CONCRETE COLUMN SCHEDULE\nC1 C2 C3", ["C1", "C2", "C3"]),
              chunk("n", "p1", "CORROSION EXPOSURE SHALL BE F0, S0, W0, AND C0 UNO", ["C0"]),
              chunk("m", "p2", "C0 AT GRID 7/D\nC0 AT 8/D", ["C0"])]
    assert [f.facts["mark"] for f in unscheduled_marks(pages, chunks)[0]] == ["C0"]
    assert unscheduled_marks(pages, chunks[:2])[0] == []


def test_a_one_row_schedule_under_a_mark_column_counts():
    """9361: the masonry wall schedule lists MW-1 alone; MW-2 on the framing plans has no row."""
    pages = SET + [page("p5", "S-401")]
    table = "LOAD BEARING MASONRY WALL REINFORCING SCHEDULE\nMARK\nNOMINAL WALL THICKNESS\nMW-1\n8\"/12\""
    plan = chunk("m", "p2", "B6-1\nMW-1\nMW-2", ["MW1", "MW2"])
    chunks = [chunk("s", "p5", table, ["MW1"]), plan]
    assert [f.facts["mark"] for f in unscheduled_marks(pages, chunks)[0]] == ["MW-2"]
    # No MARK column, or a one-letter family: one listed mark says nothing.
    chunks = [chunk("s", "p5", table.replace("MARK\n", ""), ["MW1"]), plan]
    assert unscheduled_marks(pages, chunks)[0] == []
    chunks = [chunk("s", "p5", "WALL SCHEDULE\nMARK\nW1", ["W1"]), chunk("m", "p2", "W2", ["W2"])]
    assert unscheduled_marks(pages, chunks)[0] == []


# --- The Navy tower and pier sets (public federal bids) ------------------------


def test_a_plan_legends_sample_length_is_not_an_open_item():
    legend = "D\nTOF XX'-XX\"\nTOP OF FOOTING ELEVATION FROM\nJOIST BEARING ELEVATION FROM\nJBE XXX'-XX\""
    assert rfi_checks.open_item_notes([page("p1", "S-002")], [chunk("c1", "p1", legend)])[0] == []
    # Nothing beside it spells the letters out: a value somebody left blank.
    plan = "WF3.0\nTOF XX'-XX\"\nSTEP FOOTING"
    assert len(rfi_checks.open_item_notes([page("p1", "S-120")], [chunk("c1", "p1", plan)])[0]) == 1


def test_a_one_row_schedule_for_another_building_lists_its_mark():
    pages = [page("p1", "A-211"), page("p2", "A-604"), page("p3", "A-612")]
    chunks = [chunk("c1", "p1", "L5\nL5", ("L5",)),
              chunk("c2", "p2", "LOUVER SCHEDULE\nL1\nL2\nL4", ("L1", "L2", "L4"))]
    assert [f.facts["mark"] for f in rfi_checks.unscheduled_marks(pages, chunks)[0]] == ["L5"]
    chunks.append(chunk("c3", "p3", "LOUVER SCHEDULE\nL5\n5'-0\"", ("L5",)))
    assert rfi_checks.unscheduled_marks(pages, chunks)[0] == []


def test_a_table_of_something_else_owns_its_letters_on_that_sheet():
    pages = [page("p1", "A-003"), page("p2", "A-601")]
    door = chunk("c2", "p2", "DOOR SCHEDULE\nD1\nD2\nD3", ("D1", "D2", "D3"))
    diagram = chunk("c1", "p1", "D5\nD4", ("D5",))
    assert len(rfi_checks.unscheduled_marks(pages, [diagram, door])[0]) == 1
    zones = chunk("c3", "p1", "| GUARD BOOTH COMPONENTS AND CLADDING SCHEDULE |\n| WIND ZONE |\n| D4 |\n| D5 |", ("D4", "D5"))
    assert rfi_checks.unscheduled_marks(pages, [diagram, zones, door])[0] == []


def _wall_set(wall_tags="W1\nW2\nW3\nW3\nW3", table="| MASONRY WALL REINFORCING SCHEDULE |\n| MARK | SIZE |\n| W1 | 8\" |\n| W2 | 8\" |"):
    """S-110 tags W3 beside its own wall schedule of W1 and W2; the architect's W3 is a window."""
    pages = [page("p1", "A-101", discipline="architectural"), page("p2", "A-603", discipline="architectural"),
             page("p3", "S-110", discipline="structural")]
    return pages, [
        chunk("c1", "p1", "W3\nA-101\nW3", ("W3",)),
        chunk("c2", "p2", "WINDOW SCHEDULE\nW1\nW2\nW3", ("W1", "W2", "W3")),
        chunk("c3", "p3", table, ("W1", "W2")),
        chunk("c4", "p3", wall_tags, ("W1", "W2", "W3")),
    ]


def test_a_window_schedule_does_not_list_a_masonry_wall():
    found = rfi_checks.unscheduled_marks(*_wall_set())[0]
    assert [f.facts["mark"] for f in found] == ["W3"]
    assert found[0].facts["schedule"] == "MASONRY WALL REINFORCING SCHEDULE"
    assert [e["sheetNumber"] for e in found[0].evidence] == ["S-110", "S-110"]


def test_a_mark_on_its_own_schedules_sheet_needs_three_tags_and_no_row():
    assert rfi_checks.unscheduled_marks(*_wall_set("W3\nW3"))[0] == []
    # The schedule's text not read as one table: its rows are not known exactly.
    assert rfi_checks.unscheduled_marks(*_wall_set(table="MASONRY WALL REINFORCING SCHEDULE\nMARK\nW1\nW2"))[0] == []
    # "W6 STAIR COLUMN" is a steel section.
    pages, chunks = _wall_set("W1")
    pages.append(page("p4", "S-435", discipline="structural"))
    chunks.append(chunk("c5", "p4", "GROUT\nW6 STAIR COLUMN", ("W6",)))
    assert rfi_checks.unscheduled_marks(pages, chunks)[0] == []


def test_samples_on_sheets_never_seen_before_are_not_open_items():
    """The false findings of the first scan of two unseen sets (8981, River Bend)."""
    pages = [page("p1", "S-001"), page("p2", "G-020")]

    def found(text, pid="p1"):
        return open_item_notes(pages, [chunk("c", pid, text)])[0]

    assert not found("T.O.\n= TOP OF ________\nTBD\n= TO BE DETERMINED\nTOC\n= TOP OF COLUMN")
    assert not found("B/ FTG ELEV. NOTED THUS\n[±XX'-XX\"] ON PLAN")
    assert not found("5.\n[ x'-xx\" ]\nINDICATES BOTTOM OF FOOTING ELEVATION")
    assert not found('SUBSCRIPT (XX")\nPARTITION HEIGHT IN')
    assert not found('JOISTS MARKED "XXKSP" (DEPTH = "XX" AS SHOWN ON PLAN) INDICATE STEEL')  # VA Salem S001
    assert not found('CLASS LEGEND\nEXIT\nXX"\nXX"\n6', "p2")
    # still open: a real blank dimension, and a bare one on a sheet with no legend
    assert found("MAXIMUM OF X'-XX\" OC")
    assert found('SLAB EDGE\nXX"\nTYP')


def test_a_formula_a_tag_row_and_a_sheet_family_are_not_missing_sheets():
    pages = [page("p1", "A-101"), page("p2", "P-100"), page("p3", "S-531"), page("p4", "I-101A")]
    index = chunk("i", "p1", "SHEET INDEX\n" + "\n".join(f"{s} TITLE" for s in ("A-101", "P-100", "S-531", "I-101A", "A-102", "A-103")))

    def missing(text):
        return [f.facts["missingSheet"] for f in dangling_references(pages, [chunk("c", "p2", text), index])[0]]

    assert missing("I(frontage)=\n[F/P-0.25]W/30") == []
    assert missing("5\nFS-110\n110\" FLAT SCREEN DISPLAY") == []
    assert missing("REFERENCE SHEET I-100'S FOR FURNITURE LAYOUTS") == []
    assert missing("SEE DETAIL 4/S521.00, DETAIL 5/S-521") == ["S-521"]


def test_a_general_sheets_schedule_is_used_by_any_trades_plan():
    """Madison 9289 schedules its heaters on a general sheet (GM2) and tags them on M101."""
    from dataclasses import replace

    pages, chunks = _bp_project("P1 P2 P1")
    pages[0] = replace(pages[0], discipline="general")
    assert rfi_checks.schedules_never_used(pages, chunks)[0] == []


def test_a_revit_varies_tag_on_a_structural_sheet_gives_no_value():
    """Madison 9289 02 S101 prints the tank's base slab "TSE = <varies>"; the engineer had to re-issue
    01 S101's footing schedule, whose first row read <varies>. An electrical schedule means it (9610 E602)."""
    from dataclasses import replace

    slab = chunk("c1", "p1", '18" CONCRETE BASE SLAB\nTSE = <varies>')
    [f], _ = open_item_notes([replace(page("p1", "S101"), discipline="structural")], [slab])
    assert f.facts["note"] == "TSE = <varies>" and f.confidence == "medium" and "in place of a value" in f.question
    row = chunk("c1", "p1", "FOUNDATION PLAN\nFOOTING SCHEDULE\nMARK\nSIZE\n<varies>\nF3-0\n3'-0\"")
    [f], _ = open_item_notes([replace(page("p1", "S101"), discipline="structural")], [row])
    assert f.facts["note"] == "FOOTING SCHEDULE: <varies>"
    assert open_item_notes([replace(page("p1", "E602"), discipline="electrical")], [slab])[0] == []


def test_a_geotechnical_engineer_is_not_the_designer():
    said = "SUBGRADE TO BE DETERMINED BY\n%s ENGINEER - SEE\nREPORT FOR REQUIREMENTS"
    for who, count in (("GEOTECH", 0), ("STRUCTURAL", 1)):
        assert len(open_item_notes([page("p1", "S301")], [chunk("c1", "p1", said % who)])[0]) == count


def test_an_abbreviation_list_in_two_columns_defines_tbd():
    """Madison 8595 G001: the letters in one column, the meanings in another."""
    letters, meanings = chunk("c1", "p1", "TAN\nTBD\nTD"), chunk("c2", "p1", "Tangent\nTo Be Determined\nTrench Drain")
    assert open_item_notes([page("p1", "G001")], [letters, meanings])[0] == []
    assert len(open_item_notes([page("p1", "G001")], [letters])[0]) == 1
    assert len(open_item_notes([page("p1", "G001")], [letters, meanings, chunk("c3", "p1", "BEAM SIZE TBD")])[0]) == 1


def test_a_length_symbol_is_no_lintel():
    # 7952 S-309 / S-307 beside a lintel schedule of L1.
    assert rfi_checks.length_symbols(["2. L1, L2 = LENGTH OF SPANS 1,2", "L3 AND L4 ARE SPAN LENGTHS MEASURED"]) == {"L1", "L2", "L3", "L4"}
    assert rfi_checks.length_symbols(["LINTEL L5 IS 8 INCHES"]) == set()


def test_a_sheet_split_into_parts_is_not_missing():
    pages = [page(f"p{i}", f"S-301.{i}") for i in (1, 2)] + [page("p3", "S-201.0")]
    plan = chunk("c1", "p3", "SEE CONCRETE COLUMN SCHEDULE ON S-301.0. SEE 4/S-205.0")
    found, _ = dangling_references(pages, [plan, chunk("i", "p3", "SHEET INDEX\nS-201.0\nS-301.1\nS-301.2\nS-302.0\nS-303.0\nS-304.0")])
    assert [f.facts["missingSheet"] for f in found] == ["S-205.0"]


def test_a_schedule_is_not_called_unused_when_a_plan_was_not_uploaded():
    pages, chunks = _bp_project("P1 P2 P1")
    chunks.append(chunk("i", "p1", "SHEET INDEX\nS0.02\nS1.1A\nS1.1B\nS2.1A\nS3.10\nS3.11"))
    assert rfi_checks.schedules_never_used(pages, chunks)[0] == []


def test_a_mark_convention_and_unbuilt_columns_are_not_open_items():
    pages = [page("p1", "S-301.3")]
    said = 'OFFSET COLUMNS ARE DESIGNATED AS B(-X\'-X")-5(X\'-XX") WHERE'
    assert open_item_notes(pages, [chunk("c", "p1", said)])[0] == []
    assert open_item_notes(pages, [chunk("c", "p1", 'X-#X\n#X@XX"\n24" DIA.\nN.I.C.')])[0] == []
    assert open_item_notes(pages, [chunk("c", "p1", 'DOWELS #5@XX"\nN.I.C.')])[0]


def test_a_series_named_once_speaks_for_every_mention():
    # 7528 T-503: "ON T-600" cut off from "SERIES" by the next column.
    pages = SET + [page("p4", "T-502", 4), page("p5", "T-602", 5)]
    said = [chunk("c1", "p4", "REFER TO DOOR SCHEDULE ON T-600\nLOCAL ALARM\nSERIES"), index(sheets=("S-101", "S-102", "S-103", "T-502", "T-602"))]
    series = chunk("c2", "p4", "SEE DOOR SCHEDULE ON T-600 SERIES")
    assert len(dangling_references(pages, [*said, chunk("c3", "p4", "SEE T-600")])[0]) == 1
    assert dangling_references(pages, [*said, chunk("c3", "p4", "SEE T-600"), series])[0] == []
    # 8238: A-301's "SEE SHEET A-800" beside "REFERENCE SHEET A-800'S" is A-801, A-802, A-803.
    for run in ("REFERENCE T-600 SHEETS FOR EQUIPMENT", "REFERENCE SHEET T-600'S FOR LAYOUTS"):
        assert dangling_references(pages, [*said, chunk("c3", "p4", "SEE T-600"), chunk("c4", "p4", run)])[0] == []


def test_a_locking_receptacle_is_no_luminaire():
    assert rfi_checks._FASTENER_AFTER.match("-30R") and not rfi_checks._FASTENER_AFTER.match("-3")


def test_a_stacked_callout_in_a_set_numbered_with_two_letters():
    """VA San Diego: "17" over "AE630", a sheet never issued (bidder RFI 8417922). A pair the prefix
    table lacks counts once three of the set's sheets carry it."""
    pages = [page(f"p{i}", s) for i, s in enumerate(["AE601", "AE602", "AE611", "SF101"])]
    index = chunk("i", "p3", "SHEET INDEX\nAE601\nAE602\nAE611\nSF101\nAE612\nAE613")
    note = chunk("c", "p0", "SLIDING BREAKAWAY\n17\nAE630\nDOOR WIDTH")
    found = rfi_checks.dangling_references(pages, [index, note])[0]
    assert [f.facts["missingSheet"] for f in found] == ["AE630"]
    # one letter is a door or a room ("24" over "T100", Madison 8595)
    assert rfi_checks.stacked_references("24\nT100") == []


def test_a_keynote_tag_under_the_word_sheets_is_not_an_old_sheet_number():
    """VA San Diego AE100B: "REMOVED PER STRUC. / SHEETS" over the next keynote's tag."""
    text = "REMOVED PER STRUC.\nSHEETS\nD5\nREFER TO STRUCTURAL\nSHEETS\nD15\nPER CIVIL\nSHEETS\nD6\nPER 1/DS1"
    assert rfi_checks.old_numbering(SET, [chunk("c1", "p1", text)]) == []


def test_one_disciplines_own_sheet_index_does_not_speak_for_the_others():
    """State Center S001 lists the S sheets only: P1.1's "REFER TO P-502" is a sheet not uploaded."""
    pages = SET + [page("p4", "P-101", 4), page("p5", "P-102", 5)]
    chunks = [index(sheets=("S-101", "S-102", "S-103", "S-104", "S-105")), chunk("a", "p4", "REFER TO SHEET P-502 FOR PIPING"),
              chunk("b", "p2", "SEE 5/S-501")]
    found, notes = rfi_checks.dangling_references(pages, chunks)
    assert [f.facts["missingSheet"] for f in found] == ["S-501"]
    assert any("P-502" in n and "does not cover" in n for n in notes)
    whole = [index(sheets=("S-101", "S-102", "S-103", "P-101", "P-102")), *chunks[1:]]
    assert {f.facts["missingSheet"] for f in rfi_checks.dangling_references(pages, whole)[0]} == {"S-501", "P-502"}


def test_ray_pecs_samples_choices_and_site_sign_are_not_open_items():
    for text in ("MECHANICAL SYMBOLS\nXX\" x XX\"\nXX\" / XX\" »",
                 "33% SPLIT BETWEEN\nTHREE GRAYS, TBD\nBY ARCHITECT",
                 "JOBSITE SIGN\nCIVIL ENGINEER:\nTO BE DETERMINED"):
        assert open_item_notes([page("p1", "A-101")], [chunk("c1", "p1", text)])[0] == [], text
    # Lake Myra S1.1: a detail number never typed in; the same X's as a legend's word are not a pointer.
    [f] = open_item_notes([page("p1", "S1.1")], [chunk("c1", "p1", "REFER TO DETAIL XXXX  FOR ADDITIONAL INFORMATION.")])[0]
    assert "give the reference" in f.question
    assert open_items("DETAIL XXXX\nSECTION XX") == []


def test_a_fault_point_is_no_light_fixture():
    pages = [page("p1", "E202", discipline="electrical"), page("p2", "E101", discipline="electrical")]
    schedule = chunk("c2", "p2", "LIGHT FIXTURE SCHEDULE\nF1\nF2\nF3", ("F1", "F2", "F3"))
    run = lambda text: rfi_checks.unscheduled_marks(pages, [chunk("c1", "p1", text, ("F3", "F5")), schedule])[0]
    assert run("x F3\n45 KVA\nx F5") == []
    assert len(run("F3\n45 KVA\nF5")) == 1


def test_va_lexington_and_rockford_notes_that_are_not_open_items():
    for text in ("FOUNDATION PLAN LEGEND:\nINDICATES TOP OF FOOTING\nELEVATION\nT/F=XXX'-XX\"\nGBX",
                 "SPACING OF DIAGONALS TO BE DETERMINED BY TRUSS DESIGNER TO\nRESIST FORCES",
                 "-CORE PANEL TERMINALS\nTBL AND TBC\n-SEE FIGURE 4"):
        assert open_item_notes([page("p1", "S-100")], [chunk("c1", "p1", text)])[0] == [], text
    # The same label on a plan, spelled out nowhere, was never filled in.
    assert len(open_item_notes([page("p1", "S-100")], [chunk("c1", "p1", "HD-A\nT/F=XXX'-XX\"\nWCB")])[0]) == 1


@pytest.mark.parametrize("text,found", [
    ("REFER TO ARCH - SIZE & REINF TO\nBE CONFIRMED ONCE FINAL\nENTRY CANOPY IS SELECTED", 1),  # Sioux Falls SB101
    ("RAILING, TO BE\nDETERMINED - 3'-6\" HEIGHT", 1),  # 9361 A1002-A
    ("SIZE, SPACING AND DEPTH TO BE \nDETERMINED BY AP DESIGNER TO MEET", 0),  # 8027 S002
    ("SUMP DEPTH TBD BY\nSITE DESIGN ENGINEER", 0),  # a chamber maker's standard sheet (Sioux Falls CJ108)
    ("IF WIRED DIFFERENTLY THAN SHOWN, UNITS NEED TO\nBE CONFIRMED; SEE SHEET.", 0),  # 9610 E503
])
def test_an_open_item_broken_over_two_lines(text, found):
    assert len(open_item_notes([page("p1", "S-101")], [chunk("c1", "p1", text)])[0]) == found


def test_a_piece_of_a_long_model_number_is_not_a_mark():
    assert {"SE150", "SE150D"} <= rfi_checks.catalogue_ids(["ACE HEATERS\nSI-H-5-DW-SE150-D"])
    assert rfi_checks.catalogue_ids(["BP-1, F-10, S-101-A"]) == set()


def test_a_sheet_one_list_has_and_the_sets_own_index_leaves_out_is_raised():
    """Sioux Falls bidder question 74: MH000 lists MH401, the cover's index goes MH103, MH501."""
    cover = index(sheets=("G-001", "S-101", "S-102", "S-104", "A-101"))
    own = chunk("own", "p2", "DRAWING LIST\n" + "\n".join(f"S-10{n} TITLE" for n in (1, 2, 3, 4, 5)))
    pages = [page("p1", "S-101"), page("p2", "S-102"), page("p4", "S-104"), page("p5", "S-105")]
    plan = chunk("c1", "p4", "SEE 5/S-103")
    [finding], _ = dangling_references(pages, [plan, cover, own])
    assert finding.confidence == "medium" and "The sheet list on S-102 includes S-103, but the sheet index on S-101 does not" in finding.question
    # The cover lists a sheet that was not uploaded: this upload is not the whole set.
    partial = [p for p in pages if p.id != "p4"]
    assert dangling_references(partial, [chunk("c1", "p5", "SEE 5/S-103"), cover, own])[0] == []


def test_jennie_dean_notes_that_are_not_open_items_or_sheets():
    for text in ("FRAMING PLAN LEGEND :\n+XX'-XX\"\n=\nJOIST BEARING ELEVATION (J.B.E.) OR",
                 "(+XX'-XX\")\n=\nTOP OF STEEL (T.O.S.) ELEVATION - MEASURED",
                 "FINAL LANDSCAPE LOCATION AND SPECIES SELECTION IS\nTO BE DETERMINED AT SITE PLAN SUBMISSION."):
        assert open_item_notes([page("p1", "S-100")], [chunk("c1", "p1", text)])[0] == [], text
    assert len(open_item_notes([page("p1", "S-100")], [chunk("c1", "p1", "WF3.0\n(XX'-XX\")\nSTEP FOOTING")])[0]) == 1
    # The building code's frontage formula is no callout.
    assert rfi_checks.sheet_references("IF = [F/P-0.25] W/30") == []
    assert [r[0] for r in rfi_checks.sheet_references("SEE F/P-025")] == ["P-025"]


def test_a_door_schedule_numbered_by_room_says_nothing_about_a_room_tag():
    def found(letters):
        marks = [f"{a}{n}" for a in letters for n in range(101, 108)]
        plan = chunk("c1", "p1", "CORRIDOR\nD108", ("D108",))
        return unscheduled_marks([page("p1", "A-101"), page("p5", "A-601")],
                                 [chunk("s", "p5", "DOOR SCHEDULE\n" + "\n".join(marks), tuple(marks)), plan])[0]
    assert found("ABCD") == []
    assert [f.facts["mark"] for f in found("D")] == ["D108"]
