---
name: de-submission-gate-irene
description: Irene's copy of the DE submission gate, with her own review feedback added. Run before submitting any DE track lab (DE02 to DE05) to catch the reviewer's eight sloppiness categories before a grader does.
---

# Submission gate (Irene's copy)

Based on a colleague's `de-submission-gate`, extended with rules from Irene's own reviews: Q15 to Q17, R5 to R8, S4 to S6, P3 and P5 to P7, D2 to D4, C2, C3, X5 to X7 and G7 (see `references/feedback-ledger.md`, section "Irene's own reviews", which includes her DE02 and DE03 Evalu8 sloppiness reviews).

**Precedence and purpose.** The current lab brief, module lessons and instructions given in the session override any rule in this gate or in `lint_repo.py`; where they differ, follow them and note the difference. The gate does not promise an Evalu8 score. Its job is to find the problems it can identify and the ones already in the feedback ledger, fix them, and re-run until they clear.


Evalu8 applies a "sloppiness penalty" on top of the rubric: DE02 lost 5.45 points and DE03 lost 9.09, each scored across eight categories with file and line citations. DE01 had no repo checks, but its feedback showed one missing committed file deciding the result. This gate exists to remove those losses. Every rule traces to a real review item in `references/feedback-ledger.md`.

Run the gate twice: once when the build is feature-complete, and once after the last commit. Edits made after the first run are where stale status and dead links come from.

## Step 1: run the script

```
python scripts/lint_repo.py <repo path> --lab de05
```

Run it on a fresh clone of the repo, not the working folder: the working folder holds `.env`, which the secrets rule will always flag.

Use `--lab de02|de03|de04|de05`. It needs only Python 3.11+. It uses `ruff` if installed. It prints one PASS, FAIL, WARN or SKIP row per rule, grouped by the eight categories, with `file:line` evidence, and exits 1 on any FAIL.

- Fix every FAIL.
- Decide every WARN. Either fix it or write down why it is acceptable (a WARN with a reason is fine; an unexamined WARN is not).
- Re-run until the FAIL count is zero, then record the pass in the README "Tested on" line with the commit SHA.

The script cannot judge content. A clean run means the mechanical losses are gone, nothing more.

The script now includes the Git and Docker rules from the programme handbooks (GIT1 to GIT10, DOC1 to DOC15): conventional commits, `.gitignore` and `.gitattributes` baselines, nothing sensitive tracked, no secrets in history, clean and pushed tree, no unmerged branches, notebook outputs cleared, healthchecks, named volumes, `.env.example`, `.dockerignore`, non-root user, no credentials in the Dockerfile, ports on 127.0.0.1, `depends_on` on health, service names instead of `localhost`, no literal password with `-e`. Full format in `de-track/references/git-and-docker.md`.

## Step 2: open every link yourself

The script checks that relative links resolve. It does not check external links, slide files, or what a deck references. Open every link in the README and memo. List every file named on every slide and confirm each is committed and opens. DE01's result turned on this.

## Step 3: judgement checklist (not scriptable)

Work through these against the finished deliverables. Answer in writing; "I think so" fails.

Findings and diagnosis
- Does every fault carry a number the client reads, and is the ranking by damage?
- Is each "looks wrong, is not wrong" entry backed by what the correct value would be and how you know?
- Is every item that could not be verified assigned to a holder (who has the answer, why the client cannot supply it, what it costs)?

Decisions
- Is each rejected alternative one a competent person could choose, with the effect of choosing it measured or estimated?
- Is "Decision owner" filled, and the real time spent and who did the work recorded?
- Does "what this survives" say what happens at 3x or 500 titles, and name the next obvious requirement (multi-item orders, a new status, a column change) and how it is handled or deliberately left?

Mechanisms
- Is each new mechanism (register, runbook, quarantine, alert, refresh) shown working once, with one invented case traced from start to finish?
- Is each success status tested against a failure threshold, and does a run that missed the threshold say `incomplete`?
- Is each destructive or cleanup step idempotent, and does anything created inside a transaction have a cleanup guard if the script aborts?
- Is every run order encoded in the runner or manifest?

Plans and actions
- Does every action have a named role as owner and an effort in days?
- If a plan depends on several hires or steps, does it say which comes first if only one happens?
- Is the fallback order stated?

Writing
- Each problem is stated in one sentence before it is explained; no narration, no restating the brief (DE-01).
- Every load-bearing number has a verification step or a sensitivity range beside it (DE-01).
- Every number in a slide, memo or report traces to a named source: a query, a run id or a file (DE-01).
- Stage outputs are kept apart: one table or folder per stage, nothing mixed (past flag).
- Every shared figure agrees across memo, ADRs, report and improvement, and every count in the memo adds up from a stated total (DE02).
- Every ratio states what it compares, and the same comparison is quoted the same way everywhere (DE02).
- Names state what they hold; no name reads like a different type (DE02).
- Each stage saves its outputs the same way; errors name the stage that failed (DE02).
- Each assumption names the setting that changes it; each missing constraint is added or explained, with its cost (DE03).
- The README says where the data comes from, how to verify it (row counts or checksum) and gives one instruction per step (DE02, DE03).
- No output view or report selects personal data such as emails, and the docs say so (DE03).
- Memo: one page, no tool names, recommendation first, a confidence level, and the one thing that would change it.
- Law and licence: paraphrased, source tagged, "to confirm with our lawyer", no section numbers unless checked against the text.
- Documents agree on every shared number (counts, timings, dates). Pick each figure that appears in more than one file and compare.
- No sentence says "little could be done"; state what is possible and by when.

Git and PR format (handbook)
- One branch per step named `type/short-description`; one PR per branch with What / Why / How I tested / Checklist.
- Commits staged file by file with `git diff --staged` read before each; no direct commits on `main`.
- Submitted from `main`: approved work merged, `git log origin/main -1` shows the expected commit, and that SHA is in the README.
- If a secret was ever committed: rotated first, team lead told, and declared in the README rather than rotated quietly.

Docker (labs)
- Pinned image tags, no fallback; limits unchanged from the bundle; services healthy before any timing.
- Password from `.env` only; `docker inspect` does not expose it (use `env_file`, not `--env`).
- Benchmark data in named volumes; raw exports mounted read-only.
- Handbook items: non-root user, no credentials in the Dockerfile, ports on `127.0.0.1`, service names not `localhost`, `depends_on` with `service_healthy`, `.dockerignore` excludes `.env` and `.git`, destructive volume commands marked as such, README covers prerequisites, `.env` setup, start, access and stop.
- Where the handbook's practice-only `-e PASSWORD=devonly` differs from the lab rule, the lab rule applies.

Reproducibility and secrets
- Cloned into a new folder and run from the README with no manual step?
- Password in `.env` only. Nothing sensitive in notebook outputs, screenshots, compose files, reports or inspect output. If one was ever committed, it is declared, not quietly rotated.
- Outputs that hold client or customer data are git-ignored and have a cleanup step.
- Python version, image tags, dependency versions and tool versions (ruff, pytest) are pinned; no fallback image; the reviewed commit SHA is written down.

AI use (see `de-track/references/applied-ai.md`)
- AI-use log present for each deliverable: kept, fixed, rejected.
- Client-facing figures checked against the primary source.
- The three ownership questions answered: reproduce tomorrow, understand why it works, defend it live.

## Step 4: live-review prep (DE01 feedback, applies to DE05 drills)

- Be ready to explain database transactions and, for DE05, what an Iceberg commit guarantees (DE-01).

- Lead with the answer; keep it short.
- Name the problem before each fix.
- Say "I recommend", not "I would suggest".
- Do not say "little could be done"; say what is possible and by when.
- Give effort in days and name the owner.

## Lab-specific additions

- **DE05**: `runbooks/recovery.md` exists before the drills; a blameless post-mortem per drill within a day; container limits unchanged (compare by hand to the compose file you were given); raw exports untouched; no UDFs on the hot path; no password outside `.env`, including notebook cells and screenshots.
- **DE04**: every timing states the scale factor; the four questions are timed on the unmodified schema first; every ERD line has its tested number beside it.
- **DE03**: the race test runs unmodified, repeatedly, from a fresh load.
- **All labs**: the clean-clone run from the Git handbook (fresh `mktemp -d`, clone, follow the README exactly, run tests) is recorded with date and SHA.
- **DE02**: the clean-clone run is done and the date recorded.

## Updating this skill

When Evalu8 releases feedback for a lab (DE04 is pending), add a row to `references/feedback-ledger.md` for each item, tag the lab, the item and the date, and say whether it is scripted, judgement, or both. Then add or adjust a rule in `scripts/lint_repo.py` if it can be checked mechanically. A rule with no ledger entry should be removed.
