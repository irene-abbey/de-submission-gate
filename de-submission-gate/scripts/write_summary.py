"""Turn the JSON output of lint_repo.py into the Markdown shown on the job summary page.

Used by .github/workflows/check-lab.yml. Standard library only.

Order on the page:
  1. What was checked: repository, exact commit SHA, date and time (UTC), lab, branch or commit asked for
  2. FAIL rows
  3. WARN rows
  4. Short summary: counts, PASS and SKIP rule ids, where the full report is

Everything that comes from the checked repository (the evidence lines) is printed
inside code blocks, so it shows as plain text and cannot add links or formatting
to the page.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# The category names live only in lint_repo.py, so read them from there.
lint_repo = importlib.import_module("lint_repo")
CATEGORIES = lint_repo.CATEGORIES

EVIDENCE_SHOWN = 12  # same cap as the text report printed by lint_repo.py


def code_block(lines: list[str]) -> str:
    """Wrap lines in a fenced block whose fence is longer than any backtick run inside."""
    longest = max((len(m) for ln in lines for m in re.findall(r"`+", ln)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n" + "\n".join(lines) + f"\n{fence}"


def rule_block(r: dict) -> list[str]:
    cat = CATEGORIES[r["category"]] if 0 <= r["category"] < len(CATEGORIES) else "Other"
    out = [f"- **{r['status']} {r['rule']}**: {r['title']}  ", f"  Category: {cat}"]
    ev = r.get("evidence") or []
    if ev:
        shown = ev[:EVIDENCE_SHOWN]
        block = code_block(shown)
        out.append("")
        out += ["  " + ln for ln in block.splitlines()]
        if len(ev) > len(shown):
            out.append(
                f"  {len(ev) - len(shown)} more line(s) in lint-report.json in the artifact."
            )
    out.append("")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True, help="output of lint_repo.py --json")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--sha", required=True)
    ap.add_argument("--checked-at", required=True)
    ap.add_argument("--lab", required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--ref-kind", required=True, choices=["branch", "commit"])
    ap.add_argument("--commit-date", default="")
    ap.add_argument("--exit-code", type=int, required=True)
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--tools", default="")
    a = ap.parse_args()

    header = [
        f"- Repository: https://github.com/{a.repo}",
        f"- Commit checked: `{a.sha}`",
        f"- Commit date: {a.commit_date}" if a.commit_date else None,
        f"- Checked at: {a.checked_at}",
        f"- Lab: {a.lab}",
        f"- Branch or commit asked for: `{a.ref}` ({a.ref_kind})",
        f"- Tools: {a.tools}" if a.tools else None,
    ]
    lines: list[str] = (
        ["# Submission gate report", ""] + [h for h in header if h] + [""]
    )

    try:
        results = json.loads(Path(a.json).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        lines += [
            f"**The checker did not finish** (exit code {a.exit_code}, {type(exc).__name__}).",
            "",
            f"Open lint-report.txt in the artifact {a.artifact} for the error message.",
        ]
        print("\n".join(lines))
        return 0

    # Same order as the text report: by category, then in the order the checker ran the rules.
    results = sorted(results, key=lambda r: r["category"])
    tally = {
        s: [r for r in results if r["status"] == s]
        for s in ("FAIL", "WARN", "PASS", "SKIP")
    }
    verdict = "FAILED" if tally["FAIL"] else "PASSED"
    lines += [
        (
            f"**Result: {verdict}**: {len(tally['FAIL'])} fail, {len(tally['WARN'])} warn, "
            f"{len(tally['PASS'])} pass, {len(tally['SKIP'])} skip"
        ),
        "",
    ]
    if a.ref_kind == "commit":
        lines += [
            (
                "Note: this was checked as a single commit, not a branch, so rule GIT8 cannot see "
                "an upstream branch and reports a WARN. Run again with the branch name to check "
                "whether everything is pushed."
            ),
            "",
        ]

    for status, heading in (
        ("FAIL", "Failed rules (fix every one)"),
        ("WARN", "Warnings (fix each one or write down why it is acceptable)"),
    ):
        lines += [f"## {heading}: {len(tally[status])}", ""]
        if not tally[status]:
            lines += ["None.", ""]
        for r in tally[status]:
            lines += rule_block(r)

    lines += [
        "## Summary",
        "",
        f"- Fail: {len(tally['FAIL'])}",
        f"- Warn: {len(tally['WARN'])}",
        f"- Pass: {len(tally['PASS'])} ({', '.join(r['rule'] for r in tally['PASS'])})",
        f"- Skip: {len(tally['SKIP'])} ({', '.join(r['rule'] for r in tally['SKIP']) or 'none'})",
        (
            f"- Same line as the text report: Summary: {len(tally['PASS'])} pass, "
            f"{len(tally['FAIL'])} fail, {len(tally['WARN'])} warn, {len(tally['SKIP'])} skip"
        ),
        f"- Full report: artifact {a.artifact} (lint-report.txt and lint-report.json)",
        "- Not scripted: work through the judgement checklist in SKILL.md as well.",
        "",
    ]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
