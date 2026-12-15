"""Browser stand-ins for the two programs lint_repo.py calls: git and ruff.

A web page cannot start programs, so this module replaces shutil.which and
subprocess.run before lint_repo.py is loaded. lint_repo.py itself is not changed.

- git commands are answered from GitHub data that app.js fetched beforehand and
  wrote to a JSON file (see configure()). The answers copy what a fresh clone of
  the branch would say, the same clone the command line and the workflow use.
- ruff is the official browser build (ruff-wasm-web). app.js loads it and passes
  in two functions, check and format. This module finds the files ruff would
  check, applies the repository's ruff settings, and prints the output in the
  same shape as `ruff check --output-format=concise` and `ruff format --check`.

Anything that can only be approximated is added to NOTES, which the page shows.
"""

from __future__ import annotations

import fnmatch
import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path, PurePosixPath

NOTES: list[str] = []
_GIT: dict = {}
_RUFF = None  # JS bridge with check(source, settings_json) and format(source, settings_json)

_real_which = shutil.which
_real_run = subprocess.run


def configure(git_data_path: str, ruff_bridge) -> None:
    """Load the GitHub data and the ruff bridge, then patch which and run."""
    global _RUFF
    _GIT.clear()
    _GIT.update(json.loads(Path(git_data_path).read_text(encoding="utf-8")))
    _RUFF = ruff_bridge
    NOTES.clear()
    shutil.which = _which
    subprocess.run = _run


def _which(name, *args, **kwargs):
    if name in ("git", "ruff"):
        return f"/usr/bin/{name}"
    return _real_which(name, *args, **kwargs)


def _run(args, *pargs, cwd=None, **kwargs):
    prog = PurePosixPath(str(args[0])).name if args else ""
    if prog == "git":
        code, out, err = _git(list(map(str, args[1:])))
    elif prog == "ruff":
        code, out, err = _ruff(list(map(str, args[1:])), Path(cwd or "."))
    else:
        return _real_run(args, *pargs, cwd=cwd, **kwargs)
    if not kwargs.get("text"):
        out, err = out.encode(), err.encode()
    return subprocess.CompletedProcess(args, code, out, err)


def _note(text: str) -> None:
    if text not in NOTES:
        NOTES.append(text)


# ------------------------------------------------------------------ git


def _git(a: list[str]) -> tuple[int, str, str]:
    if a[:2] == ["rev-parse", "--git-dir"]:
        return 0, ".git\n", ""
    if a[:1] == ["ls-files"]:
        return 0, "".join(p + "\n" for p in _GIT["tracked"]), ""
    if a[:1] == ["status"]:
        return 0, "", ""  # a fresh clone has no local changes
    if a[:2] == ["rev-list", "--count"]:
        if _GIT.get("detached"):
            return (
                128,
                "",
                "fatal: HEAD does not point to a branch\n",
            )  # a single commit has no upstream
        return (
            0,
            "0\n",
            "",
        )  # the checked-out branch tracks the remote branch it came from
    if a[:2] == ["branch", "--no-merged"] and len(a) == 3:
        return _branch_no_merged(a[2])
    if a[:1] == ["log"] and "-G" in a:
        return _log_pickaxe(a)
    if a[:1] == ["log"]:
        return _log(a)
    _note(
        f"git {' '.join(a[:2])} is not emulated in the browser; the rule that uses it may differ."
    )
    return 1, "", "not emulated\n"


def _arg_after(a: list[str], flag: str, default=None):
    return a[a.index(flag) + 1] if flag in a and a.index(flag) + 1 < len(a) else default


def _log(a: list[str]) -> tuple[int, str, str]:
    n = int(_arg_after(a, "-n", "1000000"))
    fmt = next((x[len("--format=") :] for x in a if x.startswith("--format=")), "%h %s")
    lines = []
    for c in _GIT["log"][:n]:
        lines.append(
            fmt.replace("%h", c["short"])
            .replace("%s", c["subject"])
            .replace("%H", c["sha"])
        )
    return 0, "".join(x + "\n" for x in lines), ""


def _posix_to_python(pattern: str) -> str:
    classes = {
        "[:space:]": r"\s",
        "[:alpha:]": "A-Za-z",
        "[:digit:]": "0-9",
        "[:alnum:]": "A-Za-z0-9",
        "[:upper:]": "A-Z",
        "[:lower:]": "a-z",
        "[:punct:]": r"!-/:-@\[-`{-~",
    }
    for k, v in classes.items():
        pattern = pattern.replace(k, v)
    return pattern


def _log_pickaxe(a: list[str]) -> tuple[int, str, str]:
    """git log -G: commits whose diff adds or removes a line matching the pattern."""
    pattern = _posix_to_python(_arg_after(a, "-G", ""))
    flags = re.IGNORECASE if "-i" in a else 0
    rx = re.compile(pattern, flags)
    n = int(_arg_after(a, "-n", "1000000"))
    searched = _GIT["history"]
    hits = []
    for c in searched:
        if c["parents"] > 1:
            continue  # git log -G skips merge commits by default
        if any(rx.search(line) for line in c["changed_lines"]):
            hits.append(c["short"])
    _note(
        f"GIT6 is approximate: it searched the changes of the last {len(searched)} commit(s) of the "
        "checked branch only (the command line searches up to 300 commits on every branch), and "
        "GitHub leaves out the changes of very large files."
    )
    return 0, "".join(h + "\n" for h in hits[:n]), ""


def _branch_no_merged(target: str) -> tuple[int, str, str]:
    """Local branches of a fresh clone: the default branch and the checked-out branch."""
    local = _GIT["local_branches"]
    current = _GIT["branch"]
    if target not in local:
        return 128, "", f"error: malformed object name {target}\n"
    out = []
    for b in sorted(local):
        if b == target:
            continue
        if b == current:
            out.append(f"* {b}")
        elif not _GIT["merged_into"].get(b, True):
            out.append(f"  {b}")
    return 0, "".join(x + "\n" for x in out), ""


# ------------------------------------------------------------------ ruff

_DEFAULT_EXCLUDE = [
    ".bzr", ".direnv", ".eggs", ".git", ".git-rewrite", ".hg", ".ipynb_checkpoints",
    ".mypy_cache", ".nox", ".pants.d", ".pyenv", ".pytest_cache", ".pytype",
    ".ruff_cache", ".svn", ".tox", ".venv", ".vscode", "__pypackages__", "_build",
    "buck-out", "dist", "node_modules", "site-packages", "venv",
]  # fmt: skip
_SELECTION_KEYS = {
    "exclude", "extend-exclude", "include", "extend-include", "force-exclude",
    "respect-gitignore", "cache-dir", "extend", "required-version", "output-format",
    "fix", "unsafe-fixes", "fix-only", "show-fixes", "namespace-packages",
}  # fmt: skip


def _ruff_config(root: Path) -> tuple[dict, str]:
    """Settings from the repository's top-level ruff.toml, .ruff.toml or pyproject.toml."""
    for name in (".ruff.toml", "ruff.toml", "pyproject.toml"):
        p = root / name
        if not p.is_file():
            continue
        try:
            data = tomllib.loads(p.read_text(encoding="utf-8"))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError):
            continue
        if name == "pyproject.toml":
            cfg = data.get("tool", {}).get("ruff")
            if cfg is None:
                continue
            cfg = dict(cfg)
            rp = data.get("project", {}).get("requires-python")
            m = re.search(r">=\s*3\.(\d+)", rp or "")
            if m and "target-version" not in cfg:
                cfg["target-version"] = f"py3{m.group(1)}"
        else:
            cfg = dict(data)
        return cfg, name
    return {}, ""


def _globs(cfg: dict, key: str) -> list[str]:
    return list(cfg.get(key, []) or [])


def _excluded(rel: str, patterns: list[str]) -> bool:
    parts = rel.split("/")
    for pat in patterns:
        pat = pat.rstrip("/").removeprefix("./")
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel, pat + "/*"):
            return True
        if "/" not in pat and any(fnmatch.fnmatch(x, pat) for x in parts):
            return True
    return False


def _ruff_files(root: Path, cfg: dict) -> list[str]:
    exclude = _globs(cfg, "exclude") or _DEFAULT_EXCLUDE
    exclude = exclude + _globs(cfg, "extend-exclude")
    include = ["*.py", "*.pyi", "*.ipynb"] + _globs(cfg, "extend-include")
    files = []
    for rel in _GIT["tracked"]:
        p = root / rel
        if not p.is_file() or _excluded(rel, exclude):
            continue
        if any(
            fnmatch.fnmatch(PurePosixPath(rel).name, g) or fnmatch.fnmatch(rel, g)
            for g in include
        ):
            files.append(rel)
    return sorted(files)


def _per_file_ignores(cfg: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    lint = cfg.get("lint", {}) or {}
    for src in (cfg, lint):
        for key in ("per-file-ignores", "extend-per-file-ignores"):
            for glob, codes in (src.get(key) or {}).items():
                out.setdefault(glob, []).extend(codes)
    return out


def _wasm_settings(cfg: dict) -> str:
    clean = {k: v for k, v in cfg.items() if k not in _SELECTION_KEYS}
    for key in ("per-file-ignores", "extend-per-file-ignores"):
        clean.pop(key, None)
    if isinstance(clean.get("lint"), dict):
        clean["lint"] = {
            k: v
            for k, v in clean["lint"].items()
            if k not in ("per-file-ignores", "extend-per-file-ignores")
        }
    if "extend" in cfg:
        _note(
            "ruff: the setting 'extend' (settings in another file) is not read in the browser."
        )
    return json.dumps(clean)


def _code_ignored(code: str | None, rel: str, pfi: dict[str, list[str]]) -> bool:
    if not code:
        return False
    for glob, codes in pfi.items():
        matches = fnmatch.fnmatch(rel, glob) or fnmatch.fnmatch(
            PurePosixPath(rel).name, glob
        )
        if matches and any(c == "ALL" or code.startswith(c) for c in codes):
            return True
    return False


def _exe_rules_enabled(settings: str, cfg: dict) -> bool:
    """The browser build cannot see file permissions. Find out if the EXE rules are on."""
    probe = json.loads(_RUFF.check(" #!/bin/sh\n", settings))
    if not any(d.get("code") == "EXE004" for d in probe):
        return False
    lint = cfg.get("lint", {}) or {}
    ignored = list(cfg.get("ignore", []) or []) + list(lint.get("ignore", []) or [])
    return not any(c in ("EXE", "EXE0", "EXE00", "EXE001", "EXE002") for c in ignored)


def _notebook_cells(text: str) -> list[str] | None:
    try:
        nb = json.loads(text)
    except json.JSONDecodeError:
        return None
    cells = []
    for c in nb.get("cells", []):
        src = c.get("source", "")
        src = "".join(src) if isinstance(src, list) else str(src)
        cells.append(src if c.get("cell_type") == "code" else None)
    return cells


def _is_magic(src: str) -> bool:
    return any(line.lstrip().startswith(("%", "!", "?")) for line in src.splitlines())


def _check_one(rel: str, text: str, settings: str, pfi, exe_on: bool) -> list[tuple]:
    rows = []
    if rel.endswith(".ipynb"):
        cells = _notebook_cells(text)
        if cells is None:
            return [
                (rel, 1, 1, "", f"{rel}:1:1: SyntaxError: notebook is not valid JSON")
            ]
        for i, src in enumerate(cells, 1):
            if src is None or not src.strip() or _is_magic(src):
                continue
            for d in json.loads(_RUFF.check(src + "\n", settings)):
                code = d.get("code")
                if code in ("W292", "W391") or _code_ignored(code, rel, pfi):
                    continue
                r, col = d["start_location"]["row"], d["start_location"]["column"]
                rows.append(
                    (
                        rel,
                        i * 100000 + r,
                        col,
                        code,
                        _line(f"{rel}:cell {i}", r, col, d),
                    )
                )
        _note(
            "ruff: notebooks are checked cell by cell in the browser; the command line checks them as one file."
        )
        return rows
    for d in json.loads(_RUFF.check(text, settings)):
        code = d.get("code")
        if _code_ignored(code, rel, pfi):
            continue
        r, col = d["start_location"]["row"], d["start_location"]["column"]
        rows.append((rel, r, col, code, _line(rel, r, col, d)))
    if exe_on:
        first = text.split("\n", 1)[0]
        has_shebang = first.startswith("#!")
        executable = _GIT["modes"].get(rel) == "100755"
        noqa = "noqa" in first
        if (
            has_shebang
            and not executable
            and not noqa
            and not _code_ignored("EXE001", rel, pfi)
        ):
            rows.append(
                (
                    rel,
                    1,
                    1,
                    "EXE001",
                    f"{rel}:1:1: EXE001 Shebang is present but file is not executable",
                )
            )
        if executable and not has_shebang and not _code_ignored("EXE002", rel, pfi):
            rows.append(
                (
                    rel,
                    1,
                    1,
                    "EXE002",
                    f"{rel}:1:1: EXE002 The file is executable but no shebang is present",
                )
            )
    return rows


def _line(where: str, r: int, col: int, d: dict) -> str:
    code = d.get("code")
    fix = "[*] " if d.get("fix") else ""
    if not code:
        return f"{where}:{r}:{col}: {d['message']}"
    return f"{where}:{r}:{col}: {code} {fix}{d['message']}"


def _ruff(a: list[str], root: Path) -> tuple[int, str, str]:
    cfg, cfg_name = _ruff_config(root)
    settings = _wasm_settings(cfg)
    files = _ruff_files(root, cfg)
    _note(
        "R1 evidence lines are approximate: the browser build of ruff gives the same findings, but some "
        "[*] (fixable) marks and the layout of `ruff format --check` differ from the command line."
    )
    if cfg_name:
        _note(
            f"ruff settings read from {cfg_name} at the top of the repository (settings files in subfolders are not read)."
        )
    if a[:1] == ["check"]:
        pfi = _per_file_ignores(cfg)
        exe_on = _exe_rules_enabled(settings, cfg)
        rows = []
        for rel in files:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
            rows += _check_one(rel, text, settings, pfi, exe_on)
        rows.sort(key=lambda x: (x[0], x[1], x[2]))
        if not rows:
            return 0, "All checks passed!\n", ""
        out = "".join(x[4] + "\n" for x in rows)
        out += f"Found {len(rows)} error{'s' if len(rows) != 1 else ''}.\n"
        return 1, out, ""
    if a[:1] == ["format"]:
        changed, same, errors = [], 0, []
        for rel in files:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
            try:
                if rel.endswith(".ipynb"):
                    cells = _notebook_cells(text) or []
                    diff = any(
                        src is not None and src.strip() and not _is_magic(src)
                        and _RUFF.format(src + "\n", settings).rstrip("\n") != src.rstrip("\n")
                        for src in cells
                    )  # fmt: skip
                else:
                    diff = _RUFF.format(text, settings) != text
            except Exception as exc:  # noqa: BLE001  (JsException: the browser build cannot parse the file)
                errors.append(
                    f"error: Failed to parse {rel}: {str(exc).splitlines()[0][:150]}"
                )
                continue
            if diff:
                changed.append(rel)
            else:
                same += 1
        out = "".join(f"Would reformat: {rel}\n" for rel in changed)
        if changed:
            out += f"{len(changed)} file{'s' if len(changed) != 1 else ''} would be reformatted, "
            out += f"{same} file{'s' if same != 1 else ''} already formatted\n"
        else:
            out += f"{same} file{'s' if same != 1 else ''} already formatted\n"
        code = 2 if errors else (1 if changed else 0)
        return code, out, "".join(e + "\n" for e in errors)
    return 2, "", f"ruff {' '.join(a[:1])} is not emulated\n"
