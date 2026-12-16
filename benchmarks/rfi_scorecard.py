"""RFI scorecard: how many questions bidders really asked about public bid sets
the app finds by itself, per kind of question.

    python benchmarks/rfi_scorecard.py --project 9502=<project id> --project 9782-ops=<project id> ...

Reads every finding the app holds for each project (any origin: code check,
AI comparison, targeted review, any status) and scores benchmarks/
bidset_questions.json against them. A question the drawings alone cannot reveal
(`findable: false`) is reported but never counted against the app; the reason
is printed instead, because "the answer was already on S101" means raising it
would be a FALSE RFI.

The key is the expected OUTPUT only: nothing in it is passed to the app.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter, defaultdict
from fnmatch import fnmatch
from pathlib import Path

KEY = Path(__file__).with_name("bidset_questions.json")
VERDICTS = Path(__file__).with_name("rfi_precision_verdicts.json")


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9*]", "", s.upper())


def matches(question: dict, finding: dict) -> bool:
    """Evidence on every `sheets` entry and every `mentions` entry in the
    wording. 'A|B' means either; '*' in a sheet is a wildcard ('A3*'). Pure."""
    named = {_norm(e.get("sheetNumber") or "") for e in finding.get("evidence") or []}
    for entry in question.get("sheets", []):
        if not any(fnmatch(n, _norm(alt)) for alt in entry.split("|") for n in named if n):
            return False
    text = _norm(f"{finding.get('subject', '')} {finding.get('question', '')}")
    return all(any(_norm(alt) in text for alt in m.split("|")) for m in question.get("mentions", []))


def score(questions: list[dict], findings: dict[str, list[dict]]) -> dict:
    """Per question: hit / miss / not findable. Pure."""
    rows = []
    for q in questions:
        if q["set"] not in findings:
            continue
        if not q.get("findable"):
            rows.append({**q, "result": "not findable"})
            continue
        hit = next((f for f in findings[q["set"]] if matches(q, f)), None)
        rows.append({**q, "result": "hit" if hit else "miss",
                     "by": f"{hit['checkType']} ({hit.get('origin')})" if hit else None})
    return {"rows": rows}


def report(result: dict, findings: dict[str, list[dict]]) -> str:
    rows = result["rows"]
    by_type: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        by_type[r["type"]][r["result"]] += 1
    out = ["Per kind of question (findable from drawings only):",
           f"  {'type':18} {'findable':>8} {'found':>6} {'not findable':>13}"]
    total = Counter()
    for t, c in sorted(by_type.items()):
        n = c["hit"] + c["miss"]
        total.update(c)
        out.append(f"  {t:18} {n:>8} {c['hit']:>6} {c['not findable']:>13}")
    n = total["hit"] + total["miss"]
    out.append(f"  {'ALL':18} {n:>8} {total['hit']:>6} {total['not findable']:>13}")
    if n:
        out.append(f"\nFound {total['hit']} of {n} findable questions ({100 * total['hit'] / n:.0f}%)."
                   f" n={n}: one question moves this by {100 / n:.0f} points.")
    out.append("\nEach question:")
    for r in rows:
        why = r.get("by") or r.get("whyNot") or ""
        out.append(f"  [{r['result']:12}] {r['id']:14} {r['type']:16} {why}")
    reasons = Counter(r["whyNot"] for r in rows if r["result"] == "not findable")
    if reasons:
        out.append("\nNot findable from the drawings: " + ", ".join(f"{k} {v}" for k, v in reasons.most_common()))
    out.append("\nFindings the app raised per set (all of them, matched or not):")
    for s, fs in findings.items():
        out.append(f"  {s}: {len(fs)} — " + ", ".join(f"{k} {v}" for k, v in Counter(f['checkType'] for f in fs).most_common()))
    return "\n".join(out)


def load_findings(project_id: str) -> list[dict]:
    import psycopg

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        rows = conn.execute(
            'SELECT "checkType", subject, question, evidence, origin::text, status::text '
            'FROM rfi_candidates WHERE "projectId" = %s', (project_id,)).fetchall()
    return [dict(zip(("checkType", "subject", "question", "evidence", "origin", "status"), r)) for r in rows]


def without_false(findings: dict[str, list[dict]], verdicts: list[dict]) -> dict[str, list[dict]]:
    """Drop findings hand-judged false (rfi_precision_verdicts.json): a finding that is
    wrong must not count as the hit on a bidder's question it happens to mention. Pure."""
    false = {(v["set"], v["check"], v["subject"]) for v in verdicts if v["verdict"] == "false"}
    return {s: [f for f in fs if (s, f["checkType"], f["subject"]) not in false] for s, fs in findings.items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", action="append", required=True, metavar="SET=PROJECT_ID")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    questions = json.loads(KEY.read_text())["questions"]
    findings = {s: load_findings(p) for s, p in (a.split("=", 1) for a in args.project)}
    findings = without_false(findings, json.loads(VERDICTS.read_text())["verdicts"])
    result = score(questions, findings)
    print(json.dumps(result, indent=1, default=str) if args.json else report(result, findings))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
