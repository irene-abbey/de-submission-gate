# Feedback ledger

Each rule in the gate, with the Evalu8 item that produced it. Status: S = scripted in `lint_repo.py` (rule id), J = judgement checklist, S+J = both.

Penalties are per category, in multiples of about 0.364 points.

| Category | DE02 | DE03 |
|---|---|---|
| Readability, naming, formatting | -0.36 | -0.73 |
| Structure and script organization | -0.73 | -0.73 |
| Correctness and analytical rigor | -1.09 | -2.18 |
| Pipeline reliability and orchestration | -1.09 | -2.18 |
| Data quality and schema contracts | -1.09 | -1.09 |
| Reproducibility and dependencies | -0.73 | -0.73 |
| Governance and secrets | 0 | -1.09 |
| Documentation and completeness | -0.36 | -0.36 |
| **Total** | **-5.45** | **-9.09** |

DE01: no repo checks, no penalty. Content and live-review feedback only. DE04: not yet released. DE05: not yet submitted.

## DE03 items (Kloud Kart PostgreSQL, -9.09)

| Item | Rule | Status |
|---|---|---|
| One-line `DO $$ ... $$` guard and dense single-line SQL assertions in tests 13 and 14 | R3 SQL broken across lines | S |
| INSERTs jammed onto single lines | R3 | S |
| Migration numbering skips (03, 04, 08, 12, 16) with no explanation | S3 numbered files no gaps | S |
| Fixture-specific tests (06, 07) mixed with generic fresh-load tests | Separate historical fixtures from fresh-load tests | J |
| Directory executed only via Python, coupling stated late | State hidden coupling where the directory is introduced | J |
| Asserts exactly 692 historical orphans | C1 magic numbers in asserts; assert the invariant | S+J |
| Fixture ids hardcoded and duplicating a computed value | Derive fixture ids the same way everywhere | J |
| Order, item and log ids tied to one run date | Document derivation or parameterise | J |
| `5 AS initial_stock` assumed by a reconciliation | Do not assume fixture values silently | J |
| Destructive cleanup not idempotent (re-run fails its own guard) | Cleanup detects already-cleaned state and exits | J |
| Verification order only in README prose | S1 run order in a runner or manifest | S |
| Trigger created in a transaction, persists if script aborts | Cleanup guard for anything created mid-script | J |
| Magic threshold `900101` explained only by a comment | State the invariant explicitly | J |
| Test requires one fixture product but does not tighten its contract | Tighten or document the dependency | J |
| Python version not pinned (README says 3.14.4 verified) | X1 Python pinned | S |
| "Obtain an authorized image" if the tag is unavailable | X3 no fallback image; fail instead | S |
| Clone URL with no commit SHA | X4 record reviewed commit SHA | S |
| Password visible to Docker inspect privileges | G4 and J: use an env file with restricted permissions or a secrets mount | S+J |
| Publication packages with customer data kept private only by instruction | G3 output folders git-ignored; cleanup step | S+J |
| "Verification pending" at line 4 against "all 38 passed" at line 212 | Q1 stale status words; reconcile | S+J |
| Several timing figures and a provisional target in one README | One labelled results table | J |
| Verification-order paragraph omits files | List every file in the order | J |

DE03 content items: a full cart (one order holds several products, all or nothing, locked in product id order); constrain the status column to the five statuses.

## DE02 items (StreamVault, -5.45)

| Item | Rule | Status |
|---|---|---|
| `date: ______` left in README | Q1 placeholders | S |
| Non-standard line length justified in a paragraph | Trim to one clause | J |
| Bare tuples with no field names in a test | Name fields or comment | J |
| Concatenated one-liner of print calls | Split to a readable list | J |
| Outputs from different tools share one `out/` folder and overwrite | Each tool writes its own subfolder | J |
| `explore/` excluded from linting | R2 no folder excluded from the linter | S |
| Unit test reads the real `data/input/` | C2 tests use fixture copies | S |
| One flag covers both 80x and 0.01x | Split or document conflated flags | J |
| Threshold asserted but constant not named at its definition | Name and document constants where defined | J |
| More than 5% fetch failures still exits `complete` | P1 status gated by a threshold; write `incomplete` | S+J |
| Silent snapshot rebuild doubles runtime | Log as a distinct outcome | J |
| Fixture placeholders `reason_detail="x"`, `stage="load"`, `run_at="t"` | D1 realistic fixture values | S |
| `pd.NA` set by a nested conditional with no dtype contract test | Assert the dtype contract explicitly | J |
| "Tested on" line blank | Q1 blank field | S |
| Ruff outside requirements, version not stated | X2 pin ruff and pytest | S+J |
| Dead links after renumbering (ADR-008 to ADR-002) | Q2 dead links, Q3 ADR references | S |
| Long run-on table cell | R4 | S |

DE02 content items: use `append_to_response=credits` to halve API calls; finish decision notes with no placeholders and a file reference for every reference.

## DE01 items (Kloud Kart strategy, content and live review)

| Item | Rule | Status |
|---|---|---|
| Register and appendix not committed; README links dead; deck slides 4 and 10 point to unopenable files | Q2 links resolve; open every link; list files named on every slide | S+J |
| Register never shown working | Show each mechanism working once with an invented case | J |
| Law kept at principle level | Q12 no section numbers or quoted legal text; "to confirm with our lawyer" | S+J |
| Deck did not match committed files | Deck matches what is committed | J |
| Which hire first if only one is found | State fallback order | J |
| Developer time in days; Operations owner unnamed | Owner and effort in days on every action | J |
| Live review: answers too long | Lead with the answer; keep it short | J |
| Fixes started without naming the problem | Name the problem before each fix | J |
| "I would suggest" | Say "I recommend" | J |
| "Little could be done" about the existing complaint | State what is possible and by when | J |
| README links not opened before submitting | Open every link | J |

## DE04 items

Not yet released by Evalu8. Add rows here when feedback arrives.

## DE05 items

Not yet submitted. The password rule and the container limits are graded by the brief itself (L3, G1, G4 cover the mechanical part).

## Rules from the brief, not from feedback

| Rule | Source | Script id |
|---|---|---|
| `runbooks/recovery.md` before the drills | DE05 brief | L1 |
| Postmortems in `postmortems/` | DE05 brief | L2 |
| Container limits unchanged | DE05 brief | L3 |
| Raw exports untouched | DE05 brief | L4 |
| No UDFs on the hot path | DE05 05A | L5 |
| Conventional commits `type(scope): description` | Git handbook | GIT1 |
| `.gitignore` baseline and `.gitattributes` | Git handbook | GIT2, GIT3 |
| Nothing sensitive tracked; no secrets in history | Git handbook, section 10 | GIT4, GIT6 |
| Everything committed, pushed, merged into main | Git handbook, section 16 | GIT7 to GIT9 |
| Notebook outputs cleared | Git handbook, section 13 | GIT10 |
| Healthchecks, named volumes, `.env.example`, `.dockerignore` | DE04, DE05 bundles | DOC1 to DOC4 |
| Non-root user | Docker handbook s15, rule 9 | DOC5 |
| No credentials in Dockerfile ENV, ARG or copied files | Docker handbook s16 | DOC6 |
| Ports bound to 127.0.0.1 | Docker handbook s18, rule 6 | DOC7 |
| `depends_on` with `service_healthy` | Docker handbook case 7 | DOC8 |
| Service names, never `localhost`, between containers | Docker handbook s8, rule 5 | DOC9 |
| `.dockerignore` excludes `.git`, `.env`, `.env.*` | Docker handbook s14 | DOC10 |
| Dependencies copied before code (build cache) | Docker handbook case 4 | DOC11 |
| No literal password with `-e` / `--env` | Docker handbook s16, DE03 review | DOC12 |
| Volume-deleting commands flagged as destructive | Docker handbook cases 3, 6, 9 | DOC13 |
| README: prerequisites, `.env` setup, start, access, stop | Docker handbook capstone | DOC14 |
| `$$VAR` in healthchecks | Docker handbook case 7 | DOC15 |
| Template headings exact | `templates.md` | Q4 to Q8 |
| Decision owner filled | DE02 review (section M) | Q9 |
| Memo free of tool names | Client memo template | Q10 |

## Irene's own reviews (DE-01 to DE-03 live reviews and Evalu8 feedback)

Added 15 December 2026. Items from Irene's own reviews that are not already covered above.

| Item | Source | Rule | Status |
|---|---|---|---|
| Documents left unfinished (empty headings) | DE-01 review | Q15 no empty headings | S |
| Docs contradict the code or each other (versions, counts) | Past sloppiness flag | Q16 versions agree across docs (counts: judgement) | S+J |
| Mixed naming conventions | Past sloppiness flag | R5 snake_case only in Python | S |
| Dead code | Past sloppiness flag | R6 every top-level function is called (ruff F841 covers unused variables) | S+J |
| Stage order defined in more than one place | Past sloppiness flag | S4 stage names listed only in `run_pipeline.py` | S |
| No handling for a stage failing midway | Past sloppiness flag | P3 runner catches, records and exits non-zero | S |
| Unchecked labels and empty inputs | Past sloppiness flag | D2 each reader checks empty input or labels | S+J |
| Low-count results not marked unreliable in the table itself | Past sloppiness flag | C2 rate or lift outputs carry a reliability flag | S |
| Stage outputs mixed together | Past sloppiness flag | One table or folder per stage output | J |
| Every action needs an owner and a time | DE-01 review | Q17 recommended actions name owner and time | S+J |
| State each problem in one sentence before explaining; less narration; don't restate the brief | DE-01 review | Writing checklist | J |
| Attach a verification step or sensitivity range to load-bearing numbers | DE-01 review | Writing checklist | J |
| Trace every number in slides or memos to its source | DE-01 review | Writing checklist | J |
| Know database transactions well enough to explain them | DE-01 review | Live-review prep | J |

### Irene's DE03 Evalu8 sloppiness review (Kloud Kart PostgreSQL, −6.55)

| Item | Rule | Status |
|---|---|---|
| Comment block runs into the main SELECT with no blank line | Blank line between clauses | J |
| Multi-line call indented differently from its siblings | Consistent continuation style | J |
| Temp table reused across test parts without a scoped name | Name temp objects for their scope | J |
| Fresh clone not runnable: CSVs copied in by hand | Commit a sample or add a fetch step | J |
| One monolithic test file for six scripts | One test file per script | J |
| Setup check outside the numbered sequence | S3, number it `00_` | S+J |
| Expected counts hard-coded from one load | C1 assert the invariant | S+J |
| Decimal asserted to one place from a hand calculation | C3 stated tolerance | S |
| EXISTS over a whole CTE per row | Compute once and join | J |
| Rerun behaviour of `setval` not stated in its comment | Comments state rerun behaviour | J |
| DROP VIEW then CREATE VIEW outside a transaction | P6 one transaction | S |
| "Safe to run again" asserted, not tested | P7 claim backed by a test or recorded rerun | S+J |
| Missing foreign key neither added nor explained | Every missing constraint added or explained | J |
| CHECK added without noting the lock cost | State the operational cost of each constraint | J |
| Referential integrity only in prose, not tested | Every diagnosed problem has a test | J |
| Image tag only a major version (`postgres:18`) | X7 minor version or digest | S |
| Driver required with no version | X2, X6 | S |
| Password inline in a documented command or URL | G7 secrets from .env only | S |
| README never says not to commit the real password | Say where secrets live | J |
| Personal data (emails) not confirmed absent from report views | Confirm no output selects personal data | J |
| Tests write to real rows without saying so | Header states what tests touch | J |
| Data source location, checksum and row counts missing | README states where the data comes from and how to verify it | J |
| A figure's query referenced by file, not linked | Link the exact heading or inline the query | J |
| Assumptions don't say where to change them | Each assumption names its setting | J |

### Irene's DE02 Evalu8 sloppiness review (−7.26)

| Item | Rule | Status |
|---|---|---|
| Module-level mutable dict written by a function | R7 | S |
| Name that reads like a different type (`digits` for a DataFrame) | Names state what they hold | J |
| One name reassigned three times with different grains | R8 | S+J |
| Stages save their outputs differently | Uniform save contract: each stage returns what it owns | J |
| Output clear-down incomplete, and a failed run leaves partial output that looks complete | P5 | S+J |
| Measurement tool imports from the runner script | S6 | S |
| Ratios and counts disagree between memo, ADRs and improvement | Documents agree on every shared figure | J |
| Bare re-raise loses which stage failed | Name the stage in the error, or `raise ... from` | J |
| Outcome vocabulary hard-coded in two stages | S5 | S |
| Expected header never asserted | D3 | S |
| Hand-maintained column list not checked before a merge | Assert the columns exist first | J |
| Suspicious input only printed as a warning | D4 | S+J |
| Stated versions that do not exist; docs contradict pins | X5 | S |
| Three hand pins, no lock | X6 | S |
| Seed not explicit at the call site | Seeds explicit where used | J |
| README gives two conflicting instructions | One clear instruction per step | J |
| Memo arithmetic not reconcilable with the id account | Every count in a memo adds up from a stated total | J |
