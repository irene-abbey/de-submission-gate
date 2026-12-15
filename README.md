# DE submission gate

This repository checks a Data Engineering lab repository for the problems our graders deduct points for (the sloppiness review). You start a check by hand from the Actions tab, give it a lab repository link, and read the report in your browser.

The checker is `scripts/lint_repo.py`. It only reads the lab repository. It never runs any code from it and never changes it.

There are two ways to run it:

- **The web page:** https://irene-abbey.github.io/de-submission-gate/ (public lab repositories only; see "The web page" below).
- **The workflow:** the Run workflow button in the Actions tab (see "How to run a check").

Both run the same `scripts/lint_repo.py`.

## Files

- `scripts/lint_repo.py`: the checker. One PASS, FAIL, WARN or SKIP row per rule, grouped by the eight review categories.
- `scripts/write_summary.py`: turns the checker's results into the report page you see after a run.
- `.github/workflows/check-lab.yml`: the workflow (the automated job GitHub runs for you).
- `SKILL.md`: how to use the gate, plus the judgement checklist the script cannot do.
- `references/feedback-ledger.md`: where every rule comes from.
- `web/index.html`, `web/app.js`, `web/style.css`: the web page.
- `web/browser_shim.py`: browser stand-ins for git and ruff, loaded before `lint_repo.py` (see "The web page").
- `.github/workflows/pages.yml`: publishes the web page to GitHub Pages.

## The web page

Address: https://irene-abbey.github.io/de-submission-gate/

1. Paste the link of a **public** lab repository. These forms all work: `https://github.com/owner/repo`, `github.com/owner/repo`, a link ending in `.git` or `/`, and `https://github.com/owner/repo/tree/branch-name`.
2. Choose the lab. There is no default, so you cannot run the wrong lab by accident.
3. Leave the branch empty to check the default branch, or type a branch name or a commit SHA.
4. Click **Run check**. The first check loads Python and ruff into the browser (about 24 MB before compression; your browser keeps it for later checks), then takes a few seconds.

The report shows the commit SHA that was checked, the eight categories with every rule's PASS, FAIL, WARN or SKIP and its evidence, then the summary line. **Copy report** and **Download report** give the same text layout as the command line, with the header lines on top.

**What it checks.** Everything `lint_repo.py` checks, with the same rules file: the page loads `lint_repo.py` from this site and runs it unchanged in Pyodide (Python compiled to run inside a web browser). The page reads the repository through GitHub: the file list from GitHub's API (its programming interface), the file contents from raw.githubusercontent.com.

**What is approximate.** On Kloud-Kart-History-Lab (de05) and on a test repository built to use every part of the shim, every rule had the same status as the command line. These parts can still differ, and the report says so in a yellow box:

- **GIT6 (secrets in history):** the page searches only the changes of the last 10 commits of the checked branch. The command line searches up to 300 commits on every branch. GitHub also leaves out the changes of very large files.
- **R1 (ruff) evidence lines:** the findings and the PASS or FAIL are the same, but the browser build of ruff marks some fixes with [*] that the command line does not, and `ruff format --check` lines read "Would reformat: file" instead of showing the changes. Notebooks are checked cell by cell. Only the ruff settings file at the top of the repository is read.
- **Files over about 2 MB** that the rules never read are not downloaded. An empty stand-in of the same size is used, so size and link checks still work.

**Requests.** GitHub allows 60 requests an hour to visitors who are not signed in. One check uses about 13 (one for the repository, one or two for the commit list, one for the file list, ten for the history search). The page shows how many are left and when the count resets. File downloads from raw.githubusercontent.com do not count.

**Token.** If the limit is reached, open **GitHub token** under the form and paste a fine-grained token (GitHub, your picture, Settings, Developer settings, Personal access tokens, Fine-grained tokens; public repositories need no extra permissions). The token stays in the open tab's memory only. It is never saved, never put in the address bar and never logged, and it is sent only to api.github.com.

**Private repositories** cannot be checked on the page. GitHub answers "not found" for them, and the page says so. Use the workflow instead.

**Safety.** Everything that comes from the checked repository (file names, evidence lines, commit messages) is shown as plain text, never as HTML, so a repository cannot add code to the page. The page also blocks scripts from any site except itself and cdn.jsdelivr.net.

## How the rules reach the page

The page has no copy of the rules. When `scripts/lint_repo.py` changes on main, the **Publish the web page** workflow copies it next to the page and publishes both, in about a minute. To update the rules:

1. Replace `scripts/lint_repo.py` (and add the ledger row, see below).
2. Commit and push.

Nothing else changes: the Run workflow button uses the new file at once, and the page uses it after the publish run finishes. The report header shows the first 12 characters of the rules file's SHA-256 (a fingerprint of the file), so you can see which version ran.

## How to run a check

1. Open this repository on GitHub and click the **Actions** tab.
2. In the left list, click **Check a lab repository**.
3. On the right, click **Run workflow**. A small form opens.
4. Fill in the form:
   - **Lab repository link**: the address of the lab repository, for example `https://github.com/irene-abbey/Kloud-Kart-History-Lab`. A link ending in `.git` also works. Links to a folder or file inside a repository (with `/tree/` or `/blob/`) are refused.
   - **Which lab rules to apply**: pick de02, de03, de04 or de05.
   - **Branch or commit to check**: leave `main` to check the latest commit on main, or type another branch name, or a commit SHA (the commit's ID, for example `b9530f4`).
5. Click the green **Run workflow** button. After a few seconds a new run appears in the list. Its title shows the link, the branch or commit, and the lab.
6. Click the run. Wait until the dot next to it turns green (no rule failed) or red (at least one rule failed, or the check could not start). A run takes about one minute.
7. The report is on the run page itself, under the job diagram (this area is called the job summary). Scroll down to read it.

## How to read the report

The top of the report says exactly what was checked:

- **Repository**: the lab repository.
- **Commit checked**: the full commit SHA. Compare it with your final commit (`git log -1` on your laptop, or the commit list on GitHub). If they differ, you checked the wrong commit.
- **Commit date**: when that commit was made, in UTC.
- **Checked at**: when the check ran, in UTC.
- **Lab** and **Branch or commit asked for**: what you typed in the form.
- **Tools**: the Python and ruff versions used.

Then come:

1. **Result**: FAILED or PASSED, with the counts.
2. **Failed rules**: every FAIL row. Fix every one.
3. **Warnings**: every WARN row. For each one, either fix it or write down why it is acceptable. A WARN with a written reason is fine; an unexamined WARN is not.
4. **Summary**: the counts again, the PASS and SKIP rule ids, and the line `Summary: N pass, N fail, N warn, N skip`, which is the same line the checker prints in a terminal.

Under each rule, the grey box lists the evidence: file and line number, then what was found. At most 12 lines are shown per rule, the same as in the terminal. If there are more, the report says how many and where to find them.

**Branch or commit?** When you type a branch name, the check knows which remote branch the commit belongs to, so rule GIT8 (everything pushed) can pass. When you type a commit SHA, there is no branch to compare with, so GIT8 always shows a WARN, and the report says so. To confirm your final submission, check the branch (usually `main`) and compare the commit SHA at the top of the report with your final commit.

**Downloading the full report.** At the bottom of the run page, under **Artifacts**, there is a download named `lint-report-<owner>-<repo>-<first 7 characters of the SHA>`. It is a zip file with:

- `lint-report.txt`: the same header lines, then the checker's full text output.
- `lint-report.json`: the same results in JSON (a structured text format), with every evidence line.

GitHub deletes artifacts after the retention period of the repository (90 days unless changed in Settings, Actions, General).

**The run is red but there is no report.** The check did not start. The page shows why at the top, for example: the link was not of the form `https://github.com/owner/repo`, the repository could not be cloned (it does not exist or it is private), or the branch or commit does not exist.

## What the workflow does, step by step

1. Checks your three inputs before anything is downloaded. A link that is not `https://github.com/owner/repo` (with or without `.git`) is refused with a message.
2. Downloads this repository (the checker).
3. Installs the pinned Python version and the pinned ruff version.
4. Clones the lab repository with its full history (every commit, because some rules read the git log), then checks out the branch or commit you asked for.
5. Runs `lint_repo.py` on the clone, once for the text report and once for the JSON results.
6. Writes the report to the summary page.
7. Saves the text and JSON reports as a downloadable artifact.
8. Turns the run red if any rule failed. Steps 6 and 7 still happen when rules fail.

## Safety

- The workflow only reads the lab repository. It never installs its dependencies, never runs its scripts, notebooks, tests or Docker files.
- Two programs look at the files: `ruff` (which reads Python files as text and never runs them) and `git` (read-only commands such as `git log` and `git status`).
- Links inside the lab repository (symbolic links) are cloned as small text files, so nothing outside the clone is read.
- Git hooks (scripts git can run on its own) are switched off for the clone, and Git LFS files are not downloaded.
- The job only has permission to read. It uses no secrets.
- Only people with write access to this repository can start a run.

## Pinned versions

Everything is pinned, so the same commit gives the same result every time:

- Runner (the virtual machine GitHub runs the job on): `ubuntu-26.04`
- Python: `3.15.3`
- ruff: `0.17.7`
- `actions/checkout` v7.0.1, `actions/setup-python` v7.1.0, `actions/upload-artifact` v7.0.2. Each is pinned to its full commit SHA (a fixed ID that cannot be moved later, unlike a version tag), with the version written beside it as a comment.

- Web page: Pyodide 314.0.8 (Python 3.14.2) and ruff 0.17.7 (`@astral-sh/ruff-wasm-web`), both from cdn.jsdelivr.net, set at the top of `web/app.js`. Publishing uses `actions/configure-pages` v6.0.0, `actions/upload-pages-artifact` v5.0.0 and `actions/deploy-pages` v5.0.1, pinned the same way.

To update one, change it in `.github/workflows/check-lab.yml` (or `web/app.js` for the page), run a check on a repository whose result you know, and compare the counts. A newer ruff can add or change lint findings, which can change rule R1.

## How to add a new rule after a review

When a new review (for example from Evalu8) deducts points for something the gate does not catch yet:

1. **Write it down.** Open `references/feedback-ledger.md` and add a row under the right lab: the review item in one sentence, the rule id you will give it, and the status (S scripted, J judgement, S+J both). Pick a new id with the letter of its category: R readability, S structure, C correctness, P pipeline reliability, D data quality, X reproducibility, G governance, Q documentation.
2. **Decide if a script can check it.** If it needs judgement (is this number right, is this sentence clear), add it to the checklist in `SKILL.md` instead and stop here.
3. **Add the check to `scripts/lint_repo.py`.** The easiest place is the end of the function `r_personal_reviews`, just before `return out`. Copy the shape of an existing rule, for example:

   ```python
   # X8 every requirements file ends with a newline (DE06 review)
   hits = [repo.rel(p) for p in repo.files
           if p.name.startswith("requirements") and not p.read_bytes().endswith(b"\n")]
   out.append(Result("X8", 5, "WARN" if hits else "PASS",
                     "Every requirements file ends with a newline", hits[:10]))
   ```

   The parts are: the rule id, the category number (0 to 7, in the order of the list `CATEGORIES` at the top of the file), the status (use FAIL only when the grader would always deduct; use WARN when a person must judge each hit), a one-line title, and the evidence lines (file and line number where possible).
4. **Test it on your laptop.** Clone a lab repository into a new folder and run the checker on it:

   ```bash
   git clone https://github.com/irene-abbey/Kloud-Kart-History-Lab /tmp/kk-test
   python scripts/lint_repo.py /tmp/kk-test --lab de05
   ```

   Check that the new rule appears in the right category, and that it fails on a case that should fail and passes on one that should pass. The total number of rules goes up by one.
5. **Commit and push** (in this repository):

   ```bash
   git add references/feedback-ledger.md scripts/lint_repo.py
   git commit -m "feat(rules): add X8 requirements files end with a newline"
   git push
   ```

   The next run from the Actions tab uses the new rule. The web page uses it once the **Publish the web page** run (started by the push) has finished.

A rule with no row in the ledger should be removed, so every rule can be traced to a real review item.

## Checking a private repository (not set up)

The workflow only checks public repositories, because it uses no secrets. If you ever need to check a private one:

1. **Think about who can see the reports.** This repository is public (the web page needs that on the free plan), so anyone can read run logs and summaries, and any signed-in GitHub user can download artifacts. The report shows file names and lines from the checked repository. If that matters, check private repositories from a private copy of this repository instead.
2. **Create a read-only token.** On GitHub: your picture, **Settings**, **Developer settings**, **Personal access tokens**, **Fine-grained tokens**, **Generate new token**. Give it a short expiry, choose **Only select repositories** and pick the private lab repository, and under **Repository permissions** set **Contents** to **Read-only**. Leave everything else at **No access**. Copy the token.
3. **Store it as a secret** (an encrypted value only workflows can read). In this repository: **Settings**, **Secrets and variables**, **Actions**, **New repository secret**. Name it `LAB_READ_TOKEN` and paste the token.
4. **Use it only for the clone.** In `.github/workflows/check-lab.yml`, in the step **Clone the lab repository**, add the token to the step's `env:` list:

   ```yaml
   LAB_READ_TOKEN: ${{ secrets.LAB_READ_TOKEN }}
   ```

   and replace the line `if ! git clone --no-checkout \` with these two lines:

   ```bash
   auth="$(printf 'x-access-token:%s' "$LAB_READ_TOKEN" | base64 -w0)"
   if ! git -c "http.extraHeader=Authorization: basic $auth" clone --no-checkout \
   ```

   The `-c` setting applies to that one clone command only. It is not saved in the clone, so the checker never sees the token.

Delete the secret and the token when you no longer need them.
