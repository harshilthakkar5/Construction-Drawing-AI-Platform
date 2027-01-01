"""RFI precision: of the findings the app raises on the public bid sets, how many
are real. The scorecard (rfi_scorecard.py) measures what we FIND; this measures
what we would make a person read for nothing.

    python benchmarks/rfi_precision.py --project 9502=<project id> --project 8027=<project id> ...

The text checks are RE-RUN from the current code against each project's stored
pages and chunks, so a rule change shows up here before any re-scan. Findings
from checks that need the PDFs or a model (grids, geometry, AI) are read from the
last scan in the database. Each is scored against benchmarks/rfi_precision_verdicts.json,
hand verdicts keyed on (set, check, subject). A finding nobody has judged is listed
as UNJUDGED and left out of the rate: guessing it would make the number a claim.

Needs DATABASE_URL (workers env). Free: no model is called.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workers" / "src"))

VERDICTS = Path(__file__).with_name("rfi_precision_verdicts.json")
TEXT_CHECKS = {"dangling_reference", "unscheduled_mark", "open_item_note", "tag_value_conflict",
               "undefined_tag", "door_not_on_plan", "deferral_loop", "missing_plan_level",
               "schedule_not_used", "pit_depth_conflict", "stair_gap",
               "slab_thickness_conflict", "element_value_conflict", "level_elevation_conflict",
               "footing_top_at_slab", "mark_note_conflict", "concrete_item_no_detail", "datum_conflict", "roof_plan_missing",
               "schedule_missing", "base_plate_missing", "existing_foundation_joint", "design_delegated_drawn", "pit_base_missing", "expansion_joint_no_floor"}


def score(findings: list[dict], verdicts: dict[tuple, str]) -> dict:
    """Count verdicts over (set, check, subject) findings. Pure."""
    counts, unjudged, false = Counter(), [], []
    for f in findings:
        v = verdicts.get((f["set"], f["check"], f["subject"]))
        counts[v or "unjudged"] += 1
        if v is None:
            unjudged.append(f)
        elif v == "false":
            false.append(f)
    real = counts["real"] + counts["real-other-trade"]
    judged = real + counts["false"]
    return {"counts": counts, "precision": real / judged if judged else None, "unjudged": unjudged, "false": false}


def current_findings(set_name: str, project_id: str) -> list[dict]:
    import psycopg
    import rfi_checks
    import rfi_review
    import rfi_scan

    pages, chunks = rfi_scan.load(project_id)
    fresh, _ = rfi_checks.run_all(pages, chunks, grids=None, only=TEXT_CHECKS)
    # The scan's own project-scope filter (interiors, rebar…), so the re-run sees what a person would.
    fresh, _ = rfi_review.without_out_of_scope_sheets(
        fresh, rfi_review.out_of_scope_pages(project_id, rfi_review.project_out_of_scope(project_id)))
    out = [{"set": set_name, "check": f.check_type, "subject": f.subject, "from": "re-run"} for f in fresh]
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        rows = conn.execute('SELECT "checkType", subject FROM rfi_candidates WHERE "projectId" = %s',
                            (project_id,)).fetchall()
    out += [{"set": set_name, "check": c, "subject": s, "from": "last scan"} for c, s in rows if c not in TEXT_CHECKS]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", action="append", required=True, metavar="SET=PROJECT_ID")
    args = ap.parse_args()
    verdicts = {(v["set"], v["check"], v["subject"]): v["verdict"] for v in json.loads(VERDICTS.read_text())["verdicts"]}
    findings = [f for s, p in (a.split("=", 1) for a in args.project) for f in current_findings(s, p)]
    result = score(findings, verdicts)
    c = result["counts"]
    print(f"{len(findings)} findings: real {c['real']}, real other trade {c['real-other-trade']}, "
          f"false {c['false']}, unclear {c['unclear']}, unjudged {c['unjudged']}")
    if result["precision"] is not None:
        print(f"Precision (real / judged): {100 * result['precision']:.0f}%")
    for title, rows in (("FALSE (still raised)", result["false"]), ("UNJUDGED (judge and add to the verdicts file)", result["unjudged"])):
        if rows:
            print(f"\n{title}:")
            for f in rows:
                print(f"  {f['set']:11} {f['check']:22} {f['subject']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
