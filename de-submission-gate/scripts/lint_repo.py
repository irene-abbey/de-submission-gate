#!/usr/bin/env python3
"""Pre-submission hygiene check for DE track lab repositories.

Prints one PASS / FAIL / WARN / SKIP row per rule, grouped by the reviewer's
eight categories, with file:line evidence. Exit code 1 if any FAIL.

Usage:
    python lint_repo.py [REPO_PATH] [--lab de02|de03|de04|de05] [--json]

Standard library only. Rules and their origin are in
references/feedback-ledger.md. Scripted checks cannot judge content; the
judgement checklist in SKILL.md covers the rest.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__",
             ".mypy_cache", ".ruff_cache", ".pytest_cache", ".idea", ".vscode"}
TEXT_EXT = {".md", ".txt", ".py", ".sql", ".yml", ".yaml", ".toml", ".cfg",
            ".ini", ".json", ".ipynb", ".sh", ".env", ".csv", ".conf", ".rst"}
MAX_BYTES = 2_000_000

CATEGORIES = [
    "Readability, naming, formatting",
    "Structure and script organization",
    "Correctness and analytical rigor",
    "Pipeline reliability and orchestration",
    "Data quality and schema contracts",
    "Reproducibility and dependencies",
    "Governance and secrets",
    "Documentation and completeness",
]

TEMPLATES = {
    "adr": ["Status", "Date", "Decision owner", "Context", "Decision",
            "Alternatives considered", "Consequences", "What this survives"],
    "findings": ["Summary", "Reconciliation", "Findings",
                 "Looked wrong", "Could not verify"],
    "memo": ["Memo to", "From", "Date", "Subject", "What I found",
             "What I built", "What I recommend", "What I could not stand behind"],
    "improvement": ["The problem it solves", "What I built",
                    "What it is worth to", "What it cost"],
    "measurement": ["Target", "Method", "Results", "Before / after", "Caveats"],
}

MEMO_TOOLS = ["pandas", "numpy", "json", "api", "sql", "postgres", "postgresql",
              "mysql", "mongodb", "redis", "docker", "spark", "pyspark", "iceberg",
              "python", "kafka", "parquet", "csv", "git", "github", "etl", "elt",
              "tmdb", "duckdb", "ruff", "pytest"]
MEMO_JARGON = ["dataframe", "pipeline", "schema", "index", "median", "quantile",
               "snapshot", "cache", "quarantine", "orm", "repo", "script", "query",
               "idempotent", "grain", "bridge table", "orchestration"]

PLACEHOLDER_RE = re.compile(
    r"(_{4,}|\bTODO\b|\bTBD\b|\bFIXME\b|\[\[|\bLorem\b|\bXXX\b|"
    r"assistant draft|not yet Noell|verification pending|\bpending\b|"
    r"\[Noell\]|\[your name\]|<fill|<insert|\bplaceholder\b)", re.I)
BLANK_FIELD_RE = re.compile(
    r"^\s*(?:[-*]\s*)?\**(date|tested on|decision owner|owner|time spent|"
    r"commit|author)\**\s*[:|]\s*(?:_*|-|n/?a|tbd|)\s*$", re.I)
SECRET_PATTERNS = [
    ("password literal", re.compile(
        r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|token)\b\s*[:=]\s*"
        r"[\"']?(?!\$\{|\$\(|<|\{|your|changeme|example|xxx|\*+|None|null|\s|\"\"|'')"
        r"[A-Za-z0-9_\-!@#$%^&*./+=]{6,}")),
    ("TMDb-style key", re.compile(r"\b[a-f0-9]{32}\b")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("connection string with password", re.compile(
        r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb)://[^:\s/@]+:[^@\s]+@")),
]
LEGAL_RE = re.compile(r"(§|\bs\.\s?\d{1,3}\b|\bsection\s+\d{1,3}\b|\bsections\s+\d{1,3})", re.I)
MAGIC_ASSERT_RE = re.compile(r"^\s*assert\b.*(==|!=|>=|<=|>|<)\s*-?\d{3,}\b")
LINK_RE = re.compile(r"(?<!\!)\[[^\]]*\]\(([^)\s#]+)(?:#[^)]*)?\)")
ADR_REF_RE = re.compile(r"\bADR[-_ ]?0*(\d{1,3})\b", re.I)


@dataclass
class Result:
    rule: str
    category: int
    status: str            # PASS FAIL WARN SKIP
    title: str
    evidence: list[str] = field(default_factory=list)


class Repo:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.files = [p for p in self._walk(self.root)]
        self.text_files = [p for p in self.files if self._is_text(p)]

    def _walk(self, d: Path):
        for p in sorted(d.iterdir()):
            if p.name in SKIP_DIRS:
                continue
            if p.is_dir():
                yield from self._walk(p)
            elif p.is_file():
                yield p

    @staticmethod
    def _is_text(p: Path) -> bool:
        if p.stat().st_size > MAX_BYTES:
            return False
        return p.suffix.lower() in TEXT_EXT or p.name in {
            "Dockerfile", "Makefile", ".gitignore", ".env", ".env.example",
            ".python-version", ".dockerignore"}

    def rel(self, p: Path) -> str:
        return str(p.relative_to(self.root))

    def lines(self, p: Path) -> list[str]:
        try:
            return p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []

    def find(self, pattern: str) -> list[Path]:
        rx = re.compile(pattern, re.I)
        return [p for p in self.files if rx.search(self.rel(p))]

    def docs(self) -> list[Path]:
        return [p for p in self.files if p.suffix.lower() == ".md"]


def ev(repo: Repo, p: Path, n: int, note: str = "") -> str:
    return f"{repo.rel(p)}:{n}" + (f"  {note}" if note else "")


# ---------------------------------------------------------------- rules

def r_format(repo: Repo) -> list[Result]:
    out: list[Result] = []
    pyfiles = [p for p in repo.files if p.suffix == ".py"]
    if not pyfiles:
        return [Result("R1", 0, "SKIP", "Formatter and linter over all folders (no .py files)")]
    # config exclusions
    excluded: list[str] = []
    for name in ("pyproject.toml", "ruff.toml", ".ruff.toml"):
        cfg = repo.root / name
        if cfg.exists():
            try:
                data = tomllib.loads(cfg.read_text(encoding="utf-8"))
            except Exception:
                continue
            ruff = data.get("tool", {}).get("ruff", data if name != "pyproject.toml" else {})
            for key in ("exclude", "extend-exclude"):
                for item in ruff.get(key, []) or []:
                    excluded.append(f"{name}: {key} contains '{item}'")
    bad = [e for e in excluded if re.search(r"test|explore|notebook|scripts|src|demo", e, re.I)]
    out.append(Result("R2", 0, "FAIL" if bad else "PASS",
                      "No code folder excluded from the linter", bad))
    exe = shutil.which("ruff")
    if not exe:
        out.append(Result("R1", 0, "WARN",
                          "ruff not installed; run `ruff check .` and `ruff format --check .` yourself over ALL folders"))
        return out
    problems: list[str] = []
    for args in (["check", ".", "--no-cache", "--output-format=concise"],
                 ["format", "--check", "--no-cache", "."]):
        proc = subprocess.run([exe, *args], cwd=repo.root, capture_output=True, text=True)
        if proc.returncode != 0:
            problems += [ln for ln in (proc.stdout + proc.stderr).splitlines() if ln.strip()][:15]
    out.append(Result("R1", 0, "FAIL" if problems else "PASS",
                      "ruff check and ruff format --check clean over every folder", problems))
    return out


def r_structure(repo: Repo) -> list[Result]:
    runners = repo.find(r"(^|/)(run_pipeline\.py|run_all\.(sh|py)|Makefile|justfile|pipeline\.ya?ml|manifest\.(ya?ml|json)|dvc\.ya?ml)$")
    out = [Result("S1", 1, "PASS" if runners else "FAIL",
                  "Run order is encoded in a runner or manifest, not only in README prose",
                  [repo.rel(p) for p in runners] if runners else
                  ["no runner (run_pipeline.py, Makefile, run_all.*, manifest) found"])]
    readme = repo.root / "README.md"
    if readme.exists() and runners:
        txt = readme.read_text(encoding="utf-8", errors="replace")
        names = [p.name for p in runners]
        if not any(n in txt or n.split(".")[0] in txt for n in names):
            out.append(Result("S2", 1, "WARN", "README does not mention the runner by name", names))
    return out


def r_style(repo: Repo) -> list[Result]:
    long_sql: list[str] = []
    long_cell: list[str] = []
    for p in repo.files:
        if p.suffix == ".sql":
            for n, line in enumerate(repo.lines(p), 1):
                if len(line) > 110 or re.search(r"\bDO\s*\$\$.*\bEND\b.*\$\$", line, re.I):
                    long_sql.append(ev(repo, p, n, f"{len(line)} chars"))
        if p.suffix == ".md":
            for n, line in enumerate(repo.lines(p), 1):
                if line.lstrip().startswith("|") and len(line) > 400:
                    long_cell.append(ev(repo, p, n, f"table row of {len(line)} chars"))
    gaps: list[str] = []
    dirs: dict[Path, list[int]] = {}
    for p in repo.files:
        m = re.match(r"^(\d{2})[_-]", p.name)
        if m and p.suffix in {".sql", ".py", ".md"}:
            dirs.setdefault(p.parent, []).append(int(m.group(1)))
    for d, nums in dirs.items():
        nums = sorted(set(nums))
        missing = [x for x in range(nums[0], nums[-1] + 1) if x not in nums]
        if missing and len(nums) > 2:
            gaps.append(f"{repo.rel(d)}: numbering skips {missing[:8]} (explain in README or renumber)")
    return [
        Result("R3", 0, "WARN" if long_sql else "PASS",
               "SQL is broken across lines (no one-line guards, lines under 110 chars)", long_sql[:15]),
        Result("R4", 0, "WARN" if long_cell else "PASS",
               "No run-on table cells in markdown (split into description plus note)", long_cell[:10]),
        Result("S3", 1, "WARN" if gaps else "PASS", "Numbered files have no unexplained gaps", gaps),
    ]


def r_tests(repo: Repo) -> list[Result]:
    tests = [p for p in repo.files if p.suffix in {".py", ".sql"} and
             (p.name.startswith("test_") or p.name.endswith("_test.py") or "tests" in p.parts)]
    if not tests:
        return [Result("C1", 2, "SKIP", "Magic numbers in tests (no tests found)")]
    hits: list[str] = []
    real: list[str] = []
    fixture: list[str] = []
    for p in tests:
        for n, line in enumerate(repo.lines(p), 1):
            if MAGIC_ASSERT_RE.search(line):
                hits.append(ev(repo, p, n, line.strip()[:90]))
            if re.search(r"data/(input|raw)|REAL_[A-Z_]+|/home/|C:\\\\", line) and not line.strip().startswith("#"):
                real.append(ev(repo, p, n, line.strip()[:80]))
            if re.search(r"""\b\w+\s*=\s*["'](x|y|t|foo|bar|test|abc|tbd|n/a)["']\s*[,)]""", line):
                fixture.append(ev(repo, p, n, line.strip()[:80]))
    return [
        Result("C1", 2, "WARN" if hits else "PASS",
               "Asserts compare to named invariants, not copied counts or ids "
               "(literals of 3+ digits flagged; decide each)", hits[:25]),
        Result("C2", 2, "WARN" if real else "PASS",
               "Tests use fixture copies, not the real data/input or data/raw folders", real[:15]),
        Result("D1", 4, "WARN" if fixture else "PASS",
               "Test fixtures use realistic values, not placeholders like 'x' or 't'", fixture[:15]),
    ]


def r_reliability(repo: Repo) -> list[Result]:
    pyfiles = [p for p in repo.files if p.suffix == ".py" and "tests" not in p.parts
               and not p.name.startswith("test_")]
    complete_writers: list[str] = []
    for p in pyfiles:
        lines = repo.lines(p)
        text = "\n".join(lines).lower()
        for n, line in enumerate(lines, 1):
            if re.search(r"""["'](complete|completed|success|succeeded|ok)["']""", line, re.I) \
                    and re.search(r"status|state|write|exit", line, re.I):
                if not re.search(r"threshold|max_fail|fail_rate|failure_rate|>\s*0\.\d|allowed_fail|error_budget", text):
                    complete_writers.append(ev(repo, p, n, line.strip()[:80]))
    status = "WARN" if complete_writers else "PASS"
    out = [Result("P1", 3, status,
                  "A 'complete' status is gated by an explicit failure threshold that a test exercises",
                  complete_writers[:10] or ["no unguarded success status found (heuristic)"])]
    bare = []
    for p in pyfiles:
        for n, line in enumerate(repo.lines(p), 1):
            if re.match(r"^\s*except\s*(Exception)?\s*:\s*(pass)?\s*$", line):
                nxt = repo.lines(p)[n] if n < len(repo.lines(p)) else ""
                if "pass" in line or nxt.strip() == "pass":
                    bare.append(ev(repo, p, n, "swallowed exception"))
    out.append(Result("P2", 3, "FAIL" if bare else "PASS", "No swallowed exceptions", bare[:10]))
    return out


def r_repro(repo: Repo) -> list[Result]:
    out: list[Result] = []
    pins = []
    pv = repo.root / ".python-version"
    if pv.exists():
        pins.append(".python-version")
    pp = repo.root / "pyproject.toml"
    if pp.exists():
        try:
            if "requires-python" in tomllib.loads(pp.read_text(encoding="utf-8")).get("project", {}):
                pins.append("pyproject requires-python")
        except Exception:
            pass
    for p in repo.find(r"(^|/)Dockerfile[^/]*$"):
        if re.search(r"^FROM\s+python:\d+\.\d+", "\n".join(repo.lines(p)), re.M):
            pins.append(f"{repo.rel(p)} FROM python:X.Y")
    out.append(Result("X1", 5, "PASS" if pins else "FAIL", "Python version is pinned", pins or ["no pin found"]))
    reqs = repo.find(r"(^|/)(requirements[^/]*\.txt|pyproject\.toml|poetry\.lock|uv\.lock|Pipfile\.lock)$")
    if not reqs:
        out.append(Result("X2", 5, "FAIL", "Dependency file exists", ["none found"]))
    else:
        loose: list[str] = []
        for p in reqs:
            if p.name.startswith("requirements"):
                for n, line in enumerate(repo.lines(p), 1):
                    s = line.strip()
                    if s and not s.startswith(("#", "-")) and "==" not in s:
                        loose.append(ev(repo, p, n, s))
        out.append(Result("X2", 5, "WARN" if loose else "PASS",
                          "Dependencies pinned with == (including ruff and pytest)", loose[:15]))
    unpinned: list[str] = []
    for p in repo.files:
        if p.name.startswith("docker-compose") or p.name == "compose.yaml" or p.name == "compose.yml":
            for n, line in enumerate(repo.lines(p), 1):
                m = re.match(r"^\s*image:\s*(\S+)", line)
                if m and (":" not in m.group(1).split("/")[-1] or m.group(1).endswith(":latest")):
                    unpinned.append(ev(repo, p, n, m.group(1)))
        if p.name.startswith("Dockerfile"):
            for n, line in enumerate(repo.lines(p), 1):
                m = re.match(r"^FROM\s+(\S+)", line, re.I)
                if m and (":" not in m.group(1) or m.group(1).endswith(":latest")) and m.group(1) != "scratch":
                    unpinned.append(ev(repo, p, n, m.group(1)))
        if p.suffix in {".yml", ".yaml", ".sh", ".md"}:
            for n, line in enumerate(repo.lines(p), 1):
                if "fallback" in line.lower() and re.search(r"image|tag|latest", line, re.I):
                    unpinned.append(ev(repo, p, n, "image fallback tag: " + line.strip()[:60]))
    out.append(Result("X3", 5, "FAIL" if unpinned else "PASS",
                      "Image tags pinned; no 'latest' and no fallback tag", unpinned))
    sha_re = re.compile(r"\b[0-9a-f]{7,40}\b")
    found_sha = []
    for p in repo.docs():
        for n, line in enumerate(repo.lines(p), 1):
            if re.search(r"commit|revision|sha|tested on", line, re.I) and sha_re.search(line):
                found_sha.append(ev(repo, p, n))
    out.append(Result("X4", 5, "PASS" if found_sha else "WARN",
                      "A docs line records the commit SHA the results were produced on",
                      found_sha[:3] or ["no 'commit <sha>' line in any .md"]))
    return out


def r_governance(repo: Repo, lab: str | None) -> list[Result]:
    out: list[Result] = []
    hits: list[str] = []
    for p in repo.text_files:
        if p.name in {".env.example", "lint_repo.py"}:
            continue
        for n, line in enumerate(repo.lines(p), 1):
            for label, rx in SECRET_PATTERNS:
                if rx.search(line):
                    hits.append(ev(repo, p, n, f"{label}: {line.strip()[:50]}..."))
                    break
    out.append(Result("G1", 6, "FAIL" if hits else "PASS",
                      "No secrets in any text file, including notebook outputs", hits[:20]))
    gi = repo.root / ".gitignore"
    gi_text = gi.read_text(encoding="utf-8", errors="replace") if gi.exists() else ""
    missing = [x for x in (".env", ".venv") if x not in gi_text]
    out.append(Result("G2", 6, "FAIL" if (not gi.exists() or missing) else "PASS",
                      ".gitignore exists and covers .env and .venv",
                      [f"missing: {', '.join(missing)}"] if missing else []))
    outdirs = [d for d in ("out", "output", "outputs", "data/raw", "data/processed", "warehouse", "checkpoints", "postmortem_data")
               if (repo.root / d).exists()]
    uncovered = [d for d in outdirs if d.split("/")[0] not in gi_text and d not in gi_text]
    out.append(Result("G3", 6, "FAIL" if uncovered else "PASS",
                      ".gitignore covers every output folder present", [f"not ignored: {d}" for d in uncovered]))
    exposed: list[str] = []
    for p in repo.files:
        if p.name.startswith("docker-compose") or p.name in {"compose.yaml", "compose.yml"}:
            for n, line in enumerate(repo.lines(p), 1):
                m = re.search(r"(?i)(PASSWORD|PASSWD)\s*[:=]\s*(\S+)", line)
                if m and not m.group(2).startswith(("${", '"${', "'${")):
                    exposed.append(ev(repo, p, n, "literal password in compose"))
    out.append(Result("G4", 6, "FAIL" if exposed else "PASS",
                      "Compose reads the password from the environment, never a literal", exposed))
    env_ex = repo.root / ".env.example"
    if env_ex.exists():
        filled = [ev(repo, env_ex, n, ln.split("=")[0] + "=<value present>")
                  for n, ln in enumerate(repo.lines(env_ex), 1)
                  if re.match(r"^\w*(PASSWORD|KEY|SECRET|TOKEN)\w*\s*=\s*\S+", ln, re.I)]
        out.append(Result("G5", 6, "FAIL" if filled else "PASS", ".env.example holds no values", filled))
    return out


def classify(repo: Repo, kind: str) -> list[Path]:
    pats = {
        "adr": r"(^|/)(decisions|docs/adr|adr)/.*\.md$",
        "findings": r"findings.*\.md$",
        "memo": r"memo.*\.md$",
        "improvement": r"improvement.*\.md$",
        "measurement": r"(measurement|runtime_report|timing).*\.md$",
    }
    files = repo.find(pats[kind])
    if kind == "adr":
        files = [p for p in files if p.name.lower() != "readme.md" and "template" not in p.name.lower()]
    return files


def heading_set(repo: Repo, p: Path) -> str:
    return "\n".join(ln for ln in repo.lines(p) if ln.lstrip().startswith("#") or ln.startswith("**")).lower()


def r_docs(repo: Repo, lab: str | None) -> list[Result]:
    out: list[Result] = []
    # placeholders
    ph: list[str] = []
    for p in repo.docs():
        for n, line in enumerate(repo.lines(p), 1):
            if PLACEHOLDER_RE.search(line) or BLANK_FIELD_RE.match(line):
                ph.append(ev(repo, p, n, line.strip()[:80]))
    out.append(Result("Q1", 7, "FAIL" if ph else "PASS",
                      "No placeholders, blank fields or stale status words in any .md", ph[:30]))
    # links
    dead: list[str] = []
    for p in repo.docs():
        for n, line in enumerate(repo.lines(p), 1):
            for m in LINK_RE.finditer(line):
                tgt = m.group(1)
                if re.match(r"^(https?:|mailto:|computer:|#)", tgt):
                    continue
                if not (p.parent / tgt).resolve().exists() and not (repo.root / tgt).exists():
                    dead.append(ev(repo, p, n, f"dead link -> {tgt}"))
    out.append(Result("Q2", 7, "FAIL" if dead else "PASS", "Every relative link in every .md resolves", dead[:30]))
    # ADR numbering and references
    adrs = classify(repo, "adr")
    nums = set()
    for p in adrs:
        m = re.search(r"(\d{1,3})", p.name)
        if m:
            nums.add(int(m.group(1)))
    badrefs: list[str] = []
    for p in repo.docs() + [x for x in repo.files if x.suffix == ".py"]:
        for n, line in enumerate(repo.lines(p), 1):
            for m in ADR_REF_RE.finditer(line):
                if adrs and int(m.group(1)) not in nums:
                    badrefs.append(ev(repo, p, n, f"ADR-{m.group(1)} has no file"))
    out.append(Result("Q3", 7, "FAIL" if badrefs else ("PASS" if adrs else "SKIP"),
                      "Every ADR-NNN reference points at an existing ADR (renumbering leaves dead ones)",
                      badrefs[:20] or ([] if adrs else ["no ADR files found"])))
    # headings
    for kind, qid in (("adr", "Q4"), ("findings", "Q5"), ("memo", "Q6"), ("improvement", "Q7"), ("measurement", "Q8")):
        files = classify(repo, kind)
        if not files:
            out.append(Result(qid, 7, "WARN", f"Template headings: no {kind} file found by name"))
            continue
        miss: list[str] = []
        for p in files:
            hs = heading_set(repo, p)
            lack = [h for h in TEMPLATES[kind] if h.lower() not in hs]
            if lack:
                miss.append(f"{repo.rel(p)} lacks: {', '.join(lack)}")
        out.append(Result(qid, 7, "FAIL" if miss else "PASS",
                          f"{kind} files carry the exact template headings ({len(files)} file(s))", miss))
    # decision owner filled
    owners: list[str] = []
    for p in adrs:
        lines = repo.lines(p)
        val = None
        for i, ln in enumerate(lines):
            if re.match(r"^\W*decision owner\b", ln, re.I):
                inline = re.split(r"[:|]", ln, maxsplit=1)
                cand = inline[1].strip(" *_") if len(inline) > 1 else ""
                if not cand:
                    for nxt in lines[i + 1:]:
                        if nxt.strip():
                            cand = "" if nxt.lstrip().startswith("#") else nxt.strip(" *_")
                            break
                val = cand
                break
        if not val or re.match(r"^(_+|tbd|n/?a|-)$", val, re.I):
            owners.append(f"{repo.rel(p)}: Decision owner empty")
    if adrs:
        out.append(Result("Q9", 7, "FAIL" if owners else "PASS", "Decision owner filled in every ADR", owners))
    # memo hygiene
    memos = classify(repo, "memo")
    banned: list[str] = []
    jargon: list[str] = []
    wc: list[str] = []
    for p in memos:
        text = "\n".join(repo.lines(p))
        words = re.findall(r"\w+", text)
        if len(words) > 650:
            wc.append(f"{repo.rel(p)}: {len(words)} words (one page is roughly 500 to 600)")
        for n, line in enumerate(repo.lines(p), 1):
            low = line.lower()
            for term in MEMO_TOOLS:
                if re.search(rf"\b{re.escape(term)}\b", low):
                    banned.append(ev(repo, p, n, f"tool name '{term}'"))
            for term in MEMO_JARGON:
                if re.search(rf"\b{re.escape(term)}\b", low):
                    jargon.append(ev(repo, p, n, f"possible jargon '{term}'"))
    if memos:
        out.append(Result("Q10", 7, "FAIL" if banned else "PASS", "Memo names no tool, product or library", banned[:25]))
        out.append(Result("Q10b", 7, "WARN" if jargon else "PASS", "Memo avoids technical jargon (judge each hit)", jargon[:25]))
        out.append(Result("Q11", 7, "WARN" if wc else "PASS", "Memo fits one page", wc))
    # legal text
    legal: list[str] = []
    for p in repo.docs():
        for n, line in enumerate(repo.lines(p), 1):
            if LEGAL_RE.search(line) and re.search(r"act|law|licen[cs]e|terms|regulat|gdpr|843", line, re.I):
                legal.append(ev(repo, p, n, line.strip()[:70]))
    out.append(Result("Q12", 7, "WARN" if legal else "PASS",
                      "No section numbers or quoted legal text unless checked (paraphrase, tag source, 'to confirm with our lawyer')",
                      legal[:20]))
    # README
    rd = repo.root / "README.md"
    if not rd.exists():
        out.append(Result("Q13", 7, "FAIL", "README.md exists", ["missing"]))
    else:
        txt = rd.read_text(encoding="utf-8", errors="replace").lower()
        want = {"setup": r"venv|virtual env|setup|install", "run": r"\brun\b", "test": r"\btest",
                "tested on": r"tested on"}
        lack = [k for k, rx in want.items() if not re.search(rx, txt)]
        out.append(Result("Q13", 7, "WARN" if lack else "PASS", "README covers setup, run, tests and 'Tested on'",
                          [f"not found: {', '.join(lack)}"] if lack else []))
    # every deliverable reachable from README
    if rd.exists():
        linked = set()
        for m in LINK_RE.finditer(rd.read_text(encoding="utf-8", errors="replace")):
            linked.add((rd.parent / m.group(1)).resolve())
        unreach = []
        for kind in ("findings", "memo", "improvement", "measurement"):
            for p in classify(repo, kind):
                if p.resolve() not in linked:
                    unreach.append(f"{repo.rel(p)} not linked from README")
        out.append(Result("Q14", 7, "WARN" if unreach else "PASS", "Every deliverable is linked from the README", unreach))
    return out


def _git(repo: Repo, *args: str) -> tuple[int, str]:
    if not shutil.which("git") or not (repo.root / ".git").exists():
        return 128, ""
    proc = subprocess.run(["git", *args], cwd=repo.root, capture_output=True, text=True)
    return proc.returncode, proc.stdout


CONVENTIONAL_RE = re.compile(r"^(feat|fix|docs|test|refactor|chore|ci|perf|build|style|revert)(\([\w./-]+\))?!?: \S")
GITIGNORE_BASELINE = [".env", ".env.*", "!.env.example", "__pycache__/", ".venv/",
                      ".pytest_cache/", ".ipynb_checkpoints/", ".DS_Store"]
TRACKED_BAD_RE = re.compile(r"(^|/)(\.env|\.env\.(?!example)[^/]+|\.venv/.*|__pycache__/.*|"
                            r"\.ipynb_checkpoints/.*|\.DS_Store|Thumbs\.db|.*\.pyc)$")


def r_git(repo: Repo) -> list[Result]:
    rc, _ = _git(repo, "rev-parse", "--git-dir")
    if rc != 0:
        return [Result("GIT0", 5, "WARN", "Not a git repository, or git missing: git rules skipped")]
    out: list[Result] = []
    # commit format
    _, log = _git(repo, "log", "--format=%h %s", "-n", "200")
    bad = [ln for ln in log.splitlines() if ln and not CONVENTIONAL_RE.match(ln.split(" ", 1)[1] if " " in ln else ln)
           and not ln.split(" ", 1)[1].startswith(("Merge ", "Revert "))]
    out.append(Result("GIT1", 7, "WARN" if bad else "PASS",
                      "Commits follow type(scope): description", bad[:12]))
    # gitignore baseline
    gi = repo.root / ".gitignore"
    gtxt = gi.read_text(encoding="utf-8", errors="replace") if gi.exists() else ""
    glines = {ln.strip() for ln in gtxt.splitlines()}
    miss = [x for x in GITIGNORE_BASELINE if x not in glines and x.rstrip("/") not in glines]
    out.append(Result("GIT2", 6, "WARN" if miss else "PASS",
                      ".gitignore matches the handbook baseline", [f"missing: {', '.join(miss)}"] if miss else []))
    # gitattributes
    ga = repo.root / ".gitattributes"
    ok = ga.exists() and re.search(r"^\*\s+text=auto", ga.read_text(encoding="utf-8", errors="replace"), re.M)
    out.append(Result("GIT3", 5, "PASS" if ok else "WARN",
                      ".gitattributes sets '* text=auto eol=lf' (keep any CRLF-hashed input file out of normalisation)",
                      [] if ok else ["missing or no text=auto rule"]))
    # tracked files that should not be
    _, tracked = _git(repo, "ls-files")
    badfiles = [f for f in tracked.splitlines() if TRACKED_BAD_RE.search(f)]
    big = []
    for f in tracked.splitlines():
        fp = repo.root / f
        try:
            if fp.is_file() and fp.stat().st_size > 1_000_000 and not f.startswith("data/input"):
                big.append(f"{f} ({fp.stat().st_size // 1000} KB)")
        except OSError:
            pass
    out.append(Result("GIT4", 6, "FAIL" if badfiles else "PASS",
                      "No .env, .venv, caches or checkpoints are tracked", badfiles[:15]))
    out.append(Result("GIT5", 6, "WARN" if big else "PASS", "No tracked file over 1 MB (datasets, dumps)", big[:10]))
    # history secrets
    _, hist = _git(repo, "log", "--all", "-n", "300", "-i", "--format=%h", "-G",
                   r"(password|passwd|api[_-]?key|secret)[[:space:]]*[:=][[:space:]]*[\"']?[A-Za-z0-9_!@#$%^&*./+=-]{8,}")
    hits = [h for h in hist.splitlines() if h.strip()]
    out.append(Result("GIT6", 6, "WARN" if hits else "PASS",
                      "History holds no password or key assignment (a hit may be a placeholder: inspect, "
                      "and if real, rotate first, then declare it)", [f"commit {h}" for h in hits[:10]]))
    # working tree and branches
    _, st = _git(repo, "status", "--porcelain")
    dirty = [ln for ln in st.splitlines() if ln.strip()]
    out.append(Result("GIT7", 7, "WARN" if dirty else "PASS", "Working tree clean (everything committed)", dirty[:10]))
    rc2, ahead = _git(repo, "rev-list", "--count", "@{u}..HEAD")
    if rc2 == 0:
        out.append(Result("GIT8", 7, "WARN" if ahead.strip() not in {"0", ""} else "PASS",
                          "Everything pushed to the remote", [f"{ahead.strip()} commit(s) not pushed"] if ahead.strip() not in {"0", ""} else []))
    else:
        out.append(Result("GIT8", 7, "WARN", "No upstream set: push the branch and confirm on GitHub"))
    _, br = _git(repo, "branch", "--no-merged", "main")
    unmerged = [b.strip() for b in br.splitlines() if b.strip() and not b.strip().startswith("*")]
    out.append(Result("GIT9", 7, "WARN" if unmerged else "PASS",
                      "Every branch is merged into main or explained (submit from main)", unmerged[:10]))
    # notebooks with outputs
    nbout = []
    for p in repo.files:
        if p.suffix == ".ipynb":
            try:
                nb = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if any(c.get("outputs") for c in nb.get("cells", [])):
                    nbout.append(repo.rel(p) + ": outputs present (clear before committing)")
            except Exception:
                nbout.append(repo.rel(p) + ": unreadable notebook JSON")
    out.append(Result("GIT10", 7, "WARN" if nbout else "PASS", "Notebook outputs cleared", nbout))
    return out


def r_docker(repo: Repo) -> list[Result]:
    comps = [p for p in repo.files if p.name.startswith("docker-compose") or p.name in {"compose.yaml", "compose.yml"}]
    dfs = [p for p in repo.files if p.name.startswith("Dockerfile")]
    if not comps and not dfs:
        return []
    out: list[Result] = []
    if comps:
        nohc, binds = [], []
        for p in comps:
            text = "\n".join(repo.lines(p))
            services = re.findall(r"^  ([\w-]+):\s*$", text, re.M)
            if services and "healthcheck" not in text:
                nohc.append(f"{repo.rel(p)}: no healthcheck on any service")
            for n, line in enumerate(repo.lines(p), 1):
                if re.match(r"^\s*-\s*\./\S*:/", line) and ":ro" not in line:
                    binds.append(ev(repo, p, n, "bind mount: " + line.strip()[:60]))
        out.append(Result("DOC1", 5, "WARN" if nohc else "PASS", "Compose defines healthchecks (wait for healthy before measuring)", nohc))
        out.append(Result("DOC2", 5, "WARN" if binds else "PASS",
                          "Benchmark data lives in named volumes; bind mounts are read-only (:ro)", binds[:10]))
        uses_vars = any("${" in "\n".join(repo.lines(p)) for p in comps)
        if uses_vars:
            has_ex = (repo.root / ".env.example").exists()
            out.append(Result("DOC3", 6, "PASS" if has_ex else "FAIL", "Compose uses ${VAR} and .env.example documents them",
                              [] if has_ex else [".env.example missing"]))
    if dfs:
        miss = [repo.rel(p.parent / ".dockerignore") for p in dfs if not (p.parent / ".dockerignore").exists()]
        out.append(Result("DOC4", 5, "WARN" if miss else "PASS", ".dockerignore beside each Dockerfile", miss))
    out += r_docker_handbook(repo, comps, dfs)
    return out


SECRET_NAME = r"(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|PGPASSWORD)"


def r_docker_handbook(repo: Repo, comps: list[Path], dfs: list[Path]) -> list[Result]:
    """Rules from the AmaliTech Docker handbook (sections 15 to 19)."""
    out: list[Result] = []

    # DOC5 non-root user (rule 9, section 15.6)
    root_df = []
    for p in dfs:
        users = [ln.split(None, 1)[1].strip() for ln in repo.lines(p) if re.match(r"^\s*USER\s+\S+", ln, re.I)]
        if not users or users[-1].split(":")[0] in {"root", "0"}:
            root_df.append(repo.rel(p) + ": final USER is root or unset (add a non-root user)")
    if dfs:
        out.append(Result("DOC5", 6, "WARN" if root_df else "PASS", "Dockerfile runs the application as a non-root user", root_df))

    # DOC6 credentials in Dockerfile ENV/ARG/COPY (section 16)
    cred = []
    for p in dfs:
        for n, ln in enumerate(repo.lines(p), 1):
            m = re.match(r"^\s*(?:ENV|ARG)\s+(\w*" + SECRET_NAME + r"\w*)\s*[= ]\s*(\S+)", ln, re.I)
            if m and not m.group(2).startswith(("$", '"$')):
                cred.append(ev(repo, p, n, "credential baked into image: " + m.group(1)))
            if re.match(r"^\s*(?:COPY|ADD)\s+.*\.env\b", ln, re.I):
                cred.append(ev(repo, p, n, ".env copied into image"))
    if dfs:
        out.append(Result("DOC6", 6, "FAIL" if cred else "PASS", "No credentials in Dockerfile ENV, ARG or copied files", cred))

    # DOC7 ports bound to loopback (section 8 of Compose conventions, rule 6)
    wide = []
    for p in comps:
        in_ports = False
        for n, ln in enumerate(repo.lines(p), 1):
            if re.match(r"^\s*ports:\s*$", ln):
                in_ports = True
                continue
            if in_ports:
                m = re.match(r"^\s*-\s*[\"']?([^\"'#\s]+)", ln)
                if m:
                    spec = m.group(1)
                    if re.match(r"^(?:\$\{[^}]*\}|\d+):", spec) and not spec.startswith("127.0.0.1:") and spec.count(":") >= 1:
                        wide.append(ev(repo, p, n, "published on all interfaces: " + spec))
                else:
                    in_ports = False
    for p in repo.text_files:
        if p.suffix in {".md", ".sh", ".txt"}:
            for n, ln in enumerate(repo.lines(p), 1):
                if re.search(r"docker run\b.*\s-p\s+\d+:\d+|^\s*-p\s+\d+:\d+", ln):
                    wide.append(ev(repo, p, n, "docker run -p without 127.0.0.1"))
    if comps or dfs:
        out.append(Result("DOC7", 6, "WARN" if wide else "PASS", "Published ports bind to 127.0.0.1", wide[:10]))

    # DOC8 depends_on waits for health (case 7)
    short_dep = []
    for p in comps:
        text = "\n".join(repo.lines(p))
        if "healthcheck" in text:
            for n, ln in enumerate(repo.lines(p), 1):
                if re.match(r"^\s*depends_on:\s*$", ln):
                    nxt = repo.lines(p)[n] if n < len(repo.lines(p)) else ""
                    if re.match(r"^\s*-\s*\w", nxt):
                        short_dep.append(ev(repo, p, n, "depends_on list form starts the service, it does not wait for healthy"))
    if comps:
        out.append(Result("DOC8", 3, "WARN" if short_dep else "PASS", "depends_on uses condition: service_healthy where a healthcheck exists", short_dep))

    # DOC9 localhost used between containers (rule 5)
    lh = []
    for p in comps:
        text = "\n".join(repo.lines(p))
        if "network_mode: host" in text:
            continue
        for n, ln in enumerate(repo.lines(p), 1):
            if re.search(r"(?i)\b\w*HOST\w*\s*[:=]\s*[\"']?(?:localhost|127\.0\.0\.1)\b", ln):
                lh.append(ev(repo, p, n, ln.strip()[:60] + "  (use the service name)"))
    if comps:
        out.append(Result("DOC9", 2, "FAIL" if lh else "PASS", "Containers reach each other by service name, never localhost", lh))

    # DOC10 .dockerignore baseline (section 14)
    base_miss = []
    for p in dfs:
        di = p.parent / ".dockerignore"
        if not di.exists():
            continue
        entries = {ln.strip() for ln in repo.lines(di) if ln.strip() and not ln.startswith("#")}
        need = [".git", ".env", ".env.*", "__pycache__/"]
        miss = [e for e in need if e not in entries and e.rstrip("/") not in entries]
        if ".env" in miss:
            base_miss.append(repo.rel(di) + ": does not exclude .env (secrets reach the build context)")
        elif miss:
            base_miss.append(repo.rel(di) + ": missing " + ", ".join(miss))
    if dfs and any((p.parent / ".dockerignore").exists() for p in dfs):
        hard = any("does not exclude .env" in b for b in base_miss)
        out.append(Result("DOC10", 6, "FAIL" if hard else ("WARN" if base_miss else "PASS"),
                          ".dockerignore excludes .git, .env, .env.*, caches", base_miss))

    # DOC11 dependency layer before application code (build caching)
    cache = []
    for p in dfs:
        lines = repo.lines(p)
        pip_at = next((i for i, ln in enumerate(lines) if re.match(r"^\s*RUN\s+.*pip install", ln)), None)
        copy_all = next((i for i, ln in enumerate(lines) if re.match(r"^\s*COPY\s+(?!--from)(?:--\S+\s+)*\.\s", ln)), None)
        if pip_at is not None and copy_all is not None and copy_all < pip_at:
            cache.append(ev(repo, p, copy_all + 1, "COPY . before pip install: every code edit reinstalls dependencies"))
    if dfs:
        out.append(Result("DOC11", 5, "WARN" if cache else "PASS", "Dockerfile copies requirements before application code", cache))

    # DOC12 password on the command line or in docs (section 16, DE03 review)
    cli = []
    pat = re.compile(r"(?:-e|--env)\s+[\"']?\w*" + SECRET_NAME + r"\w*=(?!\$|<|\{|your)[^\s\"']+", re.I)
    for p in repo.text_files:
        if p.suffix in {".md", ".sh", ".txt", ".yml", ".yaml", ".py", ".ipynb"}:
            for n, ln in enumerate(repo.lines(p), 1):
                if pat.search(ln):
                    cli.append(ev(repo, p, n, ln.strip()[:60]))
    out.append(Result("DOC12", 6, "FAIL" if cli else "PASS", "No literal password passed with -e / --env (visible to docker inspect)", cli[:10]))

    # DOC13 destructive commands documented without a warning
    risky = []
    for p in repo.docs() + [q for q in repo.text_files if q.suffix == ".sh"]:
        lines = repo.lines(p)
        for n, ln in enumerate(lines, 1):
            if re.search(r"docker compose down\s+(?:.*\s)?-v|docker volume prune|system prune.*--volumes|docker volume rm", ln):
                ctx = " ".join(lines[max(0, n - 4):n + 2]).lower()
                if not re.search(r"delet|remov|lose|lost|destroy|deliberate|intention|wipe|clean slate|irreversib", ctx):
                    risky.append(ev(repo, p, n, "destructive volume command with no warning nearby"))
    out.append(Result("DOC13", 6, "WARN" if risky else "PASS", "Commands that delete volumes are flagged as destructive where documented", risky))

    # DOC14 README covers the handbook capstone sections
    readme = next((q for q in repo.docs() if q.name.lower() == "readme.md" and q.parent == repo.root), None)
    if comps and readme:
        text = "\n".join(repo.lines(readme)).lower()
        want = {
            "prerequisites": r"prerequisite|requirements|before you start",
            "start command": r"docker compose up",
            "stop command": r"docker compose (?:down|stop)",
            ".env setup": r"\.env\.example|cp \.env|copy-item",
            "how to reach the database": r"psql|adminer|localhost|connect",
        }
        miss = [k for k, rx in want.items() if not re.search(rx, text)]
        out.append(Result("DOC14", 7, "WARN" if miss else "PASS",
                          "README covers prerequisites, .env setup, start, access and stop", miss))

    # DOC15 healthcheck variables escaped with $$
    esc = []
    for p in comps:
        lines = repo.lines(p)
        for n, ln in enumerate(lines, 1):
            if re.search(r"pg_isready|CMD-SHELL", ln) and re.search(r"(?<!\$)\$\{?[A-Z_]{3,}", ln):
                esc.append(ev(repo, p, n, "single $ in healthcheck is expanded by Compose, use $$"))
    if comps:
        out.append(Result("DOC15", 3, "WARN" if esc else "PASS", "Healthcheck variables are escaped as $$VAR", esc))
    return out


def r_lab(repo: Repo, lab: str | None) -> list[Result]:
    out: list[Result] = []
    if lab != "de05":
        return out
    rb = repo.root / "runbooks" / "recovery.md"
    out.append(Result("L1", 3, "PASS" if rb.exists() else "FAIL", "runbooks/recovery.md exists (write it before the drills)",
                      [] if rb.exists() else ["missing"]))
    pm = repo.root / "postmortems"
    out.append(Result("L2", 3, "PASS" if pm.exists() and any(pm.glob("*.md")) else "WARN",
                      "postmortems/ holds a blameless post-mortem per drill"))
    comp = [p for p in repo.files if p.name.startswith("docker-compose") or p.name in {"compose.yaml", "compose.yml"}]
    info: list[str] = []
    for p in comp:
        for n, line in enumerate(repo.lines(p), 1):
            if re.search(r"\b(cpus|mem_limit|memory)\b", line):
                info.append(ev(repo, p, n, line.strip()))
    out.append(Result("L3", 5, "WARN" if info else "FAIL",
                      "Container limits unchanged (compare by hand: 05A Spark 4 CPU/6 GB, laptop 2/2 GB, 5B 2 CPU/4 GB)",
                      info or ["no limits found in compose files"]))
    if shutil.which("git") and (repo.root / ".git").exists():
        proc = subprocess.run(["git", "status", "--porcelain", "--", "data/raw"], cwd=repo.root,
                              capture_output=True, text=True)
        changed = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        out.append(Result("L4", 4, "FAIL" if changed else "PASS", "Raw exports untouched (git status on data/raw)", changed[:10]))
    udf = []
    for p in repo.files:
        if p.suffix == ".py":
            for n, line in enumerate(repo.lines(p), 1):
                if re.search(r"@udf|\budf\(|pandas_udf|\.udf\.register", line):
                    udf.append(ev(repo, p, n, line.strip()[:70]))
    out.append(Result("L5", 4, "WARN" if udf else "PASS", "No UDFs on the hot path (05A constraint)", udf[:10]))
    return out



# ---------------------------------------------------------------- Irene's own review feedback
# Each rule below traces to a row in references/feedback-ledger.md, section "Irene's own reviews".

HEADING_RE = re.compile(r"^(#{1,6})\s+\S")
VERSION_RE = re.compile(r"\b(Spark|PySpark|Iceberg|Python|pyarrow|pandas|PostgreSQL|DuckDB)\s+(\d+\.\d+)(?:\.\d+)?", re.I)
TIME_RE = re.compile(r"\b(\d+\s*(?:day|days|week|weeks|hour|hours|month|months)|by\s+(?:monday|tuesday|wednesday|thursday|friday|the end|\d)|this week|next week|next quarter|before\b)", re.I)
OWNER_RE = re.compile(r"\b(owner|finance|marketing|data team|engineer|analyst|lead|manager|platform team|nana|adwoa|i will|i'll)\b", re.I)


def r_personal(repo: Repo) -> list[Result]:
    out: list[Result] = []
    pyfiles = [p for p in repo.files if p.suffix == ".py"]

    # Q15 finish documents: no heading left empty (DE-01 review)
    empty: list[str] = []
    for p in repo.docs():
        lines = repo.lines(p)
        in_code = False
        heads = []
        for n, ln in enumerate(lines, 1):
            if ln.lstrip().startswith("```"):
                in_code = not in_code
            if not in_code and HEADING_RE.match(ln):
                heads.append((n, len(HEADING_RE.match(ln).group(1))))
        for i, (n, lvl) in enumerate(heads):
            nxt = heads[i + 1] if i + 1 < len(heads) else None
            end = nxt[0] - 1 if nxt else len(lines)
            body = [x for x in lines[n:end] if x.strip()]
            if not body and (nxt is None or nxt[1] <= lvl):
                empty.append(ev(repo, p, n, lines[n - 1].strip()[:70]))
    out.append(Result("Q15", 7, "FAIL" if empty else "PASS",
                      "No empty headings: every section has content (finish documents)", empty[:20]))

    # Q16 docs agree with each other on versions
    seen: dict[str, dict[str, str]] = {}
    for p in repo.docs():
        for n, ln in enumerate(repo.lines(p), 1):
            for m in VERSION_RE.finditer(ln):
                seen.setdefault(m.group(1).lower(), {}).setdefault(m.group(2), ev(repo, p, n))
    clash = [f"{tool}: " + "; ".join(f"{v} at {where}" for v, where in vs.items())
             for tool, vs in seen.items() if len(vs) > 1]
    out.append(Result("Q16", 7, "FAIL" if clash else "PASS",
                      "Documents agree on every tool version (major.minor)", clash))

    # R5 one naming convention in Python: snake_case
    camel: list[str] = []
    for p in pyfiles:
        for n, ln in enumerate(repo.lines(p), 1):
            if re.match(r"^\s*def\s+[a-z]+[A-Z]\w*\s*\(", ln) or re.match(r"^\s*[a-z]+[A-Z]\w*\s*=[^=]", ln):
                camel.append(ev(repo, p, n, ln.strip()[:60]))
    out.append(Result("R5", 0, "FAIL" if camel else "PASS",
                      "One naming convention: snake_case functions and variables", camel[:20]))

    # R6 no dead code: every top-level function is used somewhere
    texts = {p: "\n".join(repo.lines(p)) for p in pyfiles}
    alltext = "\n".join(texts.values())
    dead: list[str] = []
    for p in pyfiles:
        for n, ln in enumerate(repo.lines(p), 1):
            m = re.match(r"^def\s+([A-Za-z_]\w*)\s*\(", ln)
            if m and m.group(1) not in {"main"} and not m.group(1).startswith("test_"):
                if len(re.findall(rf"\b{re.escape(m.group(1))}\b", alltext)) <= 1:
                    dead.append(ev(repo, p, n, f"{m.group(1)}() is never called"))
    out.append(Result("R6", 0, "WARN" if dead else "PASS",
                      "No dead code: every top-level function is called somewhere (judge each hit)", dead[:20]))

    # S4 stage order defined in one place only
    runner = next((p for p in pyfiles if p.name == "run_pipeline.py"), None)
    dup: list[str] = []
    if runner:
        names = re.findall(r'\(\s*"(\w+)"\s*,', texts[runner])
        if len(names) >= 3:
            for p in pyfiles:
                if p == runner:
                    continue
                hits = [nm for nm in names if re.search(rf"\b{nm}\b", texts[p])]
                if len(hits) >= 3:
                    dup.append(f"{repo.rel(p)} names {len(hits)} stages: {', '.join(hits[:5])}")
    out.append(Result("S4", 1, "FAIL" if dup else ("PASS" if runner else "SKIP"),
                      "Stage order is defined only in the runner", dup or ([] if runner else ["no run_pipeline.py"])))

    # P3 a stage failing midway is handled: runner catches, records and exits non-zero
    if runner:
        t = texts[runner]
        ok = bool(re.search(r"except\b", t)) and bool(re.search(r"sys\.exit\(\s*(?:1|0 if)", t))
        out.append(Result("P3", 3, "PASS" if ok else "FAIL",
                          "A stage failing midway is caught, recorded and ends the run with a non-zero exit code",
                          [] if ok else [f"{repo.rel(runner)}: no except clause or no non-zero sys.exit"]))

    # D2 empty inputs and labels are checked before writing
    readers = [p for p in pyfiles if re.search(r"spark\.read|read_parquet|read_csv|\.csv\(|\.parquet\(", texts[p])]
    unchecked = [repo.rel(p) for p in readers if not re.search(
        r"isEmpty\(|count\(\)\s*==\s*0|==\s*0\b|not\s+\w*files|No \w+ passed|Stopped before writing|SchemaContractError|check_csv_header|group_files_by_version",
        texts[p])]
    out.append(Result("D2", 4, "WARN" if unchecked else ("PASS" if readers else "SKIP"),
                      "Every file that reads a source checks for empty input or a bad label before writing (judge each hit)",
                      unchecked[:15]))

    # C2 low-count results are marked unreliable in the table itself
    rates = [p for p in pyfiles if re.search(r"\blift\b|\brate\b|_rate\b|\bratio\b|\bconversion\b|view_to_", texts[p])]
    flagged = any(re.search(r"reliab|low_count|min_orders|min_count|sample_size|too few", texts[p]) for p in rates)
    out.append(Result("C2", 2, "PASS" if (flagged or not rates) else "FAIL",
                      "Rates and lifts carry a low-count flag in the output table, not only in the docs",
                      [] if (flagged or not rates) else [repo.rel(p) for p in rates[:10]]))

    # Q17 every recommended action names an owner and a time (DE-01 review)
    missing: list[str] = []
    for p in repo.docs():
        lines = repo.lines(p)
        in_sec = False
        for n, ln in enumerate(lines, 1):
            if HEADING_RE.match(ln):
                in_sec = bool(re.search(r"recommend|next step|action|decisions for", ln, re.I))
                continue
            if in_sec and re.match(r"^\s*(?:\d+\.|[-*])\s+\S", ln):
                if not (TIME_RE.search(ln) and OWNER_RE.search(ln)):
                    missing.append(ev(repo, p, n, ln.strip()[:70]))
    out.append(Result("Q17", 7, "WARN" if missing else "PASS",
                      "Every recommended action names an owner and a time (judge each hit)", missing[:20]))
    return out


def _py_funcs(lines: list[str]):
    """Yield (start, end) line ranges (1-based, inclusive) of each def block."""
    starts = [i for i, ln in enumerate(lines) if re.match(r"^\s*def\s+\w+\s*\(", ln)]
    for k, i in enumerate(starts):
        indent = len(lines[i]) - len(lines[i].lstrip())
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > indent):
            j += 1
        yield i + 1, j


def r_personal_reviews(repo: Repo) -> list[Result]:
    """Rules from Irene's DE02 and DE03 Evalu8 sloppiness reviews (ledger: 'Irene's own reviews')."""
    out: list[Result] = []
    pyfiles = [p for p in repo.files if p.suffix == ".py"]
    sqlfiles = [p for p in repo.files if p.suffix == ".sql"]
    texts = {p: "\n".join(repo.lines(p)) for p in pyfiles}

    # R7 module-level mutable state written by functions (DE02: timings = {})
    hits: list[str] = []
    for p in pyfiles:
        for n, ln in enumerate(repo.lines(p), 1):
            m = re.match(r"^([a-z_]\w*)\s*(?::[^=]+)?=\s*(\{\}|\[\]|dict\(\)|list\(\)|set\(\))\s*$", ln)
            if m and re.search(rf"\b{m.group(1)}\s*(\[|\.(append|update|add|setdefault|extend)\()", texts[p]):
                hits.append(ev(repo, p, n, ln.strip()))
    out.append(Result("R7", 0, "WARN" if hits else "PASS",
                      "No module-level mutable state written by functions: pass or return it", hits[:15]))

    # R8 one name, one meaning: no name assigned 3+ times in one function (DE02: leads)
    hits = []
    for p in pyfiles:
        lines = repo.lines(p)
        for a, b in _py_funcs(lines):
            counts: dict[str, list[int]] = {}
            for k in range(a, b):
                m = re.match(r"^\s+([a-z_]\w*)\s*=[^=]", lines[k])
                if m:
                    counts.setdefault(m.group(1), []).append(k + 1)
            for name, at in counts.items():
                if len(at) >= 3:
                    hits.append(ev(repo, p, at[0], f"'{name}' assigned {len(at)} times (lines {', '.join(map(str, at[:4]))})"))
    out.append(Result("R8", 0, "WARN" if hits else "PASS",
                      "Each name keeps one meaning: no variable reassigned 3+ times in one function (judge each hit)", hits[:15]))

    # S5 a vocabulary (set or list of 3+ strings) is defined once (DE02: outcome set in join and fetch)
    vocab: dict[tuple, list[str]] = {}
    for p in pyfiles:
        for n, ln in enumerate(repo.lines(p), 1):
            for m in re.finditer(r"[\[{(]\s*((?:[\"'][^\"']+[\"']\s*,\s*){2,}[\"'][^\"']+[\"'])\s*,?\s*[\]})]", ln):
                items = tuple(sorted(re.findall(r"[\"']([^\"']+)[\"']", m.group(1))))
                vocab.setdefault(items, []).append(ev(repo, p, n))
    dupv = [f"{', '.join(k[:4])}: {'; '.join(v[:3])}" for k, v in vocab.items() if len({x.split(':')[0] for x in v}) > 1]
    out.append(Result("S5", 1, "WARN" if dupv else "PASS",
                      "Each vocabulary (status values, outcomes, column lists) is defined in one place", dupv[:10]))

    # S6 tools depend on the package, not on the runner script (DE02: measure.py imports run_stages)
    hits = [ev(repo, p, n, ln.strip()) for p in pyfiles if p.name != "run_pipeline.py"
            for n, ln in enumerate(repo.lines(p), 1) if re.match(r"^\s*(from\s+run_pipeline\s+import|import\s+run_pipeline)", ln)]
    out.append(Result("S6", 1, "WARN" if hits else "PASS",
                      "No module imports from the runner script; shared code lives in the package", hits[:10]))

    # D3 source headers are asserted, not assumed (DE02: tmdb_id header never checked)
    hits = []
    for p in pyfiles:
        t = texts[p]
        if re.search(r"read_csv\(|\.csv\(", t) and not re.search(
                r"usecols|check_csv_header|\.columns\b|header.*(!=|==)|names\s*=|schema\s*\(", t):
            hits.append(repo.rel(p))
    out.append(Result("D3", 4, "WARN" if hits else "PASS",
                      "Every CSV read checks its header or columns explicitly (a renamed column must fail)", hits[:10]))

    # D4 suspicious input is an error, not a printed warning (DE02: id-like header only warned)
    hits = [ev(repo, p, n, ln.strip()[:70]) for p in pyfiles for n, ln in enumerate(repo.lines(p), 1)
            if re.search(r"print\(\s*f?[\"'](?:warning|warn)\b|warnings\.warn\(|\.warning\(", ln, re.I)]
    out.append(Result("D4", 4, "WARN" if hits else "PASS",
                      "Input problems stop the run or are recorded, not only printed as warnings (judge each hit)", hits[:10]))

    # C3 decimal results are tested with a stated tolerance (DE03: 96.4 asserted to one decimal)
    hits = []
    for p in pyfiles + sqlfiles:
        if not re.search(r"test", repo.rel(p), re.I):
            continue
        for n, ln in enumerate(repo.lines(p), 1):
            if re.search(r"(?:==|<>|!=|\s=)\s*-?\d+\.\d+\b", ln) and not re.search(r"abs\(|round\(|between|tolerance|approx|isclose", ln, re.I):
                hits.append(ev(repo, p, n, ln.strip()[:70]))
    out.append(Result("C3", 2, "WARN" if hits else "PASS",
                      "Decimal results are tested with a stated tolerance, not an exact hand-computed value", hits[:10]))

    # P5 outputs are not deleted before the run (DE02: partial output looks complete)
    hits = [ev(repo, p, n, ln.strip()[:70]) for p in pyfiles for n, ln in enumerate(repo.lines(p), 1)
            if re.search(r"shutil\.rmtree\(|\.unlink\(|os\.remove\(|clear_outputs", ln) and "orphan" not in repo.rel(p)]
    out.append(Result("P5", 3, "WARN" if hits else "PASS",
                      "A failed run cannot leave partial output that looks complete (write then swap, or mark incomplete)", hits[:10]))

    # P6 SQL DROP and CREATE of the same object are in one transaction (DE03: view missing after failure)
    hits = []
    for p in sqlfiles:
        t = "\n".join(repo.lines(p))
        if re.search(r"\bDROP\s+(VIEW|TABLE|MATERIALIZED VIEW)\b", t, re.I) and re.search(r"\bCREATE\b", t, re.I) \
                and not re.search(r"\bBEGIN\b|START TRANSACTION|CREATE OR REPLACE", t, re.I):
            hits.append(repo.rel(p))
    out.append(Result("P6", 3, "FAIL" if hits else ("PASS" if sqlfiles else "SKIP"),
                      "DROP then CREATE runs inside one transaction (or uses CREATE OR REPLACE)", hits[:10]))

    # P7 a rerun-safety claim in the docs is backed by a test or a recorded rerun (DE03)
    claims = [ev(repo, p, n, ln.strip()[:70]) for p in repo.docs() for n, ln in enumerate(repo.lines(p), 1)
              if re.search(r"safe to (re)?run|idempoten|re-?runnable|running it twice|run(ning)? (a stage )?twice", ln, re.I)]
    tested = any(re.search(r"rerun|re-run|twice|idempoten", "\n".join(repo.lines(p)), re.I)
                 for p in repo.files if re.search(r"test", repo.rel(p), re.I) and p.suffix in {".py", ".sql"})
    out.append(Result("P7", 3, "WARN" if (claims and not tested) else "PASS",
                      "Every 'safe to rerun' claim is backed by a test or a recorded rerun (judge each hit)",
                      claims[:10] if (claims and not tested) else []))

    # X5 versions stated in docs match the pins (DE02: README versions contradicted requirements)
    pins: dict[str, str] = {}
    for p in repo.files:
        if re.search(r"requirements.*\.txt$", p.name):
            for ln in repo.lines(p):
                m = re.match(r"^\s*([A-Za-z0-9_.\-]+)\s*==\s*([\w.]+)", ln)
                if m:
                    pins[m.group(1).lower()] = m.group(2)
    pyv = (repo.root / ".python-version").read_text().strip() if (repo.root / ".python-version").exists() else None
    clash = []
    for p in repo.docs():
        for n, ln in enumerate(repo.lines(p), 1):
            for name, ver in pins.items():
                for m in re.finditer(rf"\b{re.escape(name)}\s*(?:==|\s)\s*v?(\d+\.\d+(?:\.\d+)?)", ln, re.I):
                    if not ver.startswith(m.group(1)) and not m.group(1).startswith(ver):
                        clash.append(ev(repo, p, n, f"{name} {m.group(1)} in docs, pinned {ver}"))
            if pyv:
                for m in re.finditer(r"\bPython\s+(3\.\d+(?:\.\d+)?)", ln):
                    if not pyv.startswith(m.group(1)) and not m.group(1).startswith(pyv):
                        clash.append(ev(repo, p, n, f"Python {m.group(1)} in docs, .python-version {pyv}"))
    out.append(Result("X5", 5, "FAIL" if clash else "PASS",
                      "Versions stated in the docs match the pinned versions", clash[:10]))

    # X6 a full lock, not a few hand pins (DE02: three pins, no lockfile)
    reqs = [p for p in repo.files if re.search(r"requirements.*\.txt$", p.name)]
    locks = [p for p in repo.files if re.search(r"(\.lock|lock\.txt|requirements-lock.*\.txt)$", p.name)]
    thin = reqs and not locks and len(pins) < 8 and not any("--hash" in "\n".join(repo.lines(p)) for p in reqs)
    out.append(Result("X6", 5, "WARN" if thin else ("PASS" if reqs else "SKIP"),
                      "Dependencies are locked (pip freeze or a lock file), not only a few hand pins",
                      [f"{len(pins)} pinned packages, no lock file"] if thin else []))

    # X7 image tags name a minor version or digest, not only a major (DE03: postgres:18)
    hits = []
    for p in repo.files:
        if p.suffix.lower() in {".yml", ".yaml", ".md"} or p.name == "Dockerfile":
            for n, ln in enumerate(repo.lines(p), 1):
                for m in re.finditer(r"\b(?:image:\s*|FROM\s+|docker run[^\n]*?\s)([a-z0-9./\-]+):(\d+)\b(?![.\-\w])", ln):
                    hits.append(ev(repo, p, n, f"{m.group(1)}:{m.group(2)}"))
    out.append(Result("X7", 5, "WARN" if hits else "PASS",
                      "Image tags name a minor version or digest, not only a major version", hits[:10]))

    # G7 docs never show a password inside a command or URL (DE03: DATABASE_URL with <password>)
    hits = [ev(repo, p, n, ln.strip()[:70]) for p in repo.docs() for n, ln in enumerate(repo.lines(p), 1)
            if re.search(r"://[^:\s/]+:<[^>]+>@|-e\s+\w*PASSWORD=\S|PASSWORD=<", ln, re.I)]
    out.append(Result("G7", 6, "WARN" if hits else "PASS",
                      "Docs read secrets from .env or the environment, never inline in a command or URL", hits[:10]))
    return out


# ---------------------------------------------------------------- main

def assign_categories(results: list[Result]) -> None:
    default = {"R": 0, "S": 1, "C": 2, "P": 3, "D": 4, "X": 5, "G": 6, "Q": 7, "L": 3}
    explicit = {"GIT", "DOC"}
    for r in results:
        if r.rule in {"R1", "R2", "R3", "R4"}:
            r.category = 0
        elif r.category == 0 and r.rule[0] not in {"R"} and not r.rule.startswith(tuple(explicit)):
            r.category = default.get(r.rule[0], 7)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--lab", choices=["de02", "de03", "de04", "de05"])
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    root = Path(args.repo)
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    repo = Repo(root)
    results: list[Result] = []
    for fn in (r_format, r_style, r_structure, r_tests, r_reliability, r_repro):
        results += fn(repo)
    results += r_governance(repo, args.lab)
    results += r_docs(repo, args.lab)
    results += r_git(repo)
    results += r_docker(repo)
    results += r_lab(repo, args.lab)
    results += r_personal(repo)
    results += r_personal_reviews(repo)
    assign_categories(results)
    if args.json:
        print(json.dumps([r.__dict__ for r in results], indent=2))
    else:
        for ci, cname in enumerate(CATEGORIES):
            rows = [r for r in results if r.category == ci]
            if not rows:
                continue
            print(f"\n== {cname}")
            for r in rows:
                print(f"  [{r.status:4}] {r.rule:4} {r.title}")
                for e in r.evidence[:12]:
                    print(f"           {e}")
        tally = {s: sum(1 for r in results if r.status == s) for s in ("PASS", "FAIL", "WARN", "SKIP")}
        print(f"\nSummary: {tally['PASS']} pass, {tally['FAIL']} fail, {tally['WARN']} warn, {tally['SKIP']} skip")
        print("Not scripted (see SKILL.md checklist): a number per fault, genuine rejected alternatives, "
              "named owner and effort in days, each mechanism shown working once, deck and slide files, live-review prep.")
    return 1 if any(r.status == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
