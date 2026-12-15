// DE submission gate: web page version.
// Reads a public GitHub repository, runs scripts/lint_repo.py unchanged in the browser
// (Pyodide), and shows the report. Rules live only in lint_repo.py; browser stand-ins
// for git and ruff live in browser_shim.py.
//
// Safety: everything that comes from the checked repository is put on the page with
// textContent (plain text), never as HTML. The token is kept in one variable only.

const PYODIDE_VERSION = "314.0.8";
const RUFF_VERSION = "0.17.7";
const PYODIDE_URL = `https://cdn.jsdelivr.net/npm/pyodide@${PYODIDE_VERSION}/`;
const RUFF_URL = `https://cdn.jsdelivr.net/npm/@astral-sh/ruff-wasm-web@${RUFF_VERSION}/`;
const API = "https://api.github.com";
const RAW = "https://raw.githubusercontent.com";
const HISTORY_COMMITS = 10; // commits searched for rule GIT6 (one GitHub request each)
const LOG_COMMITS = 200; // lint_repo.py reads git log -n 200
const READ_ANY_SIZE = /\.(md|py|sql|ipynb|ya?ml|sh|toml|cfg|ini|rst)$|(^|\/)(Dockerfile[^/]*|docker-compose[^/]*|compose\.ya?ml|requirements[^/]*\.txt|Makefile|justfile)$/;
const FETCH_CAP = 25_000_000; // larger files are replaced by an empty stand-in of the same size
const PLACEHOLDER_CAP = 32_000_000;

const $ = (id) => document.getElementById(id);
const state = { engines: null, report: null, rate: null, busy: false };

class GateError extends Error {
  constructor(title, detail) {
    super(title);
    this.title = title;
    this.detail = detail || "";
  }
}

// ------------------------------------------------------------ link parsing

function parseLink(input) {
  let s = (input || "").trim();
  if (!s) throw new GateError("Enter a repository link.", "For example https://github.com/irene-abbey/Kloud-Kart-History-Lab");
  s = s.replace(/[?#].*$/, "").replace(/^https?:\/\//i, "").replace(/^www\./i, "");
  const parts = s.split("/").filter((p, i, a) => p !== "" || i < a.length - 1);
  while (parts.length && parts[parts.length - 1] === "") parts.pop();
  const wrong = new GateError(
    "That is not a GitHub repository link.",
    "Use the form https://github.com/owner/repo. A .git ending, a trailing slash or /tree/branch-name are fine.",
  );
  if (parts.length < 3 || parts[0].toLowerCase() !== "github.com") throw wrong;
  const owner = parts[1];
  const repo = parts[2].replace(/\.git$/i, "");
  if (!/^[A-Za-z0-9](?:-?[A-Za-z0-9]){0,38}$/.test(owner)) throw wrong;
  if (!/^[A-Za-z0-9._-]{1,100}$/.test(repo) || repo === "." || repo === "..") throw wrong;
  let branch = "";
  if (parts.length > 3) {
    if (parts[3] !== "tree" || parts.length < 5) {
      throw new GateError(
        "That link points inside a repository, not at the repository itself.",
        `Use https://github.com/${owner}/${repo}, or https://github.com/${owner}/${repo}/tree/branch-name.`,
      );
    }
    branch = decodeURIComponent(parts.slice(4).join("/"));
  }
  return { owner, repo, branch };
}

// ------------------------------------------------------------ GitHub

let token = ""; // page memory only: never stored, never in the address bar, never logged
let requestsThisCheck = 0;

function updateRate(headers) {
  const remaining = headers.get("x-ratelimit-remaining");
  const limit = headers.get("x-ratelimit-limit");
  const reset = headers.get("x-ratelimit-reset");
  if (remaining === null) return;
  state.rate = { remaining: Number(remaining), limit: Number(limit), reset: new Date(Number(reset) * 1000) };
  showRate();
}

function showRate() {
  const r = state.rate;
  if (!r) return;
  const at = r.reset.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  $("rate").textContent =
    `GitHub requests left this hour: ${r.remaining} of ${r.limit}` + (r.remaining < r.limit ? `. The count resets at ${at} (your time).` : ".");
  $("rate").classList.toggle("low", r.remaining < 15);
}

function authHeaders() {
  const h = { Accept: "application/vnd.github+json" };
  if (token) h.Authorization = `Bearer ${token}`;
  return h;
}

async function api(path, { count = true } = {}) {
  let res;
  try {
    res = await fetch(API + path, { headers: authHeaders(), cache: "no-store" });
  } catch {
    throw new GateError("Could not reach GitHub.", "Check your internet connection and try again.");
  }
  if (count) requestsThisCheck += 1;
  updateRate(res.headers);
  if (res.ok) return res.json();
  if (res.status === 401) throw new GateError("GitHub did not accept the token.", "Check the token, or clear the token box to continue without one.");
  if ((res.status === 403 || res.status === 429) && res.headers.get("x-ratelimit-remaining") === "0") {
    const at = state.rate ? state.rate.reset.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "within the hour";
    throw new GateError(
      "GitHub's request limit has been reached.",
      `Visitors who are not signed in get ${state.rate?.limit || 60} requests an hour. The limit resets at ${at} (your time). To continue now, add a GitHub token in the box below the form.`,
    );
  }
  const err = new GateError(`GitHub answered with an error (${res.status}).`, "Try again in a minute.");
  err.status = res.status;
  throw err;
}

async function raw(owner, repo, sha, path) {
  const url = `${RAW}/${owner}/${repo}/${sha}/${path.split("/").map(encodeURIComponent).join("/")}`;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const res = await fetch(url, { cache: "force-cache" });
      if (res.ok) return new Uint8Array(await res.arrayBuffer());
      if (res.status === 404) throw new GateError(`Could not download ${path}.`, "GitHub's file server answered 404.");
    } catch (e) {
      if (e instanceof GateError) throw e;
    }
    await new Promise((r) => setTimeout(r, 500 * (attempt + 1)));
  }
  throw new GateError(`Could not download ${path}.`, "GitHub's file server did not answer. Try again.");
}

async function pool(items, size, fn) {
  let next = 0;
  const workers = Array.from({ length: Math.min(size, items.length) }, async () => {
    while (next < items.length) {
      const i = next++;
      await fn(items[i], i);
    }
  });
  await Promise.all(workers);
}

// ------------------------------------------------------------ engines (Pyodide + ruff)

async function fetchText(url) {
  const res = await fetch(url, { cache: "no-cache" });
  if (!res.ok) throw new GateError(`Could not load ${url} from this site (${res.status}).`);
  return res.text();
}

function loadEngines() {
  if (state.engines) return state.engines;
  state.engines = (async () => {
    const { loadPyodide } = await import(PYODIDE_URL + "pyodide.mjs");
    const py = await loadPyodide({ indexURL: PYODIDE_URL });
    const ruff = await import(RUFF_URL + "ruff_wasm.js");
    await ruff.default({ module_or_path: RUFF_URL + "ruff_wasm_bg.wasm" });
    const workspaces = new Map();
    const jsNotes = [];
    const ws = (settings) => {
      if (!workspaces.has(settings)) {
        let w;
        try {
          w = new ruff.Workspace(JSON.parse(settings), ruff.PositionEncoding.Utf32);
        } catch (e) {
          jsNotes.push(`ruff could not use the repository's settings (${String(e).slice(0, 160)}); ruff's defaults were used.`);
          w = new ruff.Workspace({}, ruff.PositionEncoding.Utf32);
        }
        workspaces.set(settings, w);
      }
      return workspaces.get(settings);
    };
    py.registerJsModule("gate_ruff", {
      check: (src, settings) => JSON.stringify(ws(settings).check(src)),
      format: (src, settings) => ws(settings).format(src),
    });
    const [shim, rules] = await Promise.all([fetchText("./browser_shim.py"), fetchText("./lint_repo.py")]);
    py.FS.mkdirTree("/gate");
    py.FS.writeFile("/gate/browser_shim.py", shim);
    py.FS.writeFile("/gate/lint_repo.py", rules);
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(rules));
    const rulesHash = [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 12);
    py.runPython(`
import sys, io, json, runpy, contextlib, importlib, traceback
sys.path.insert(0, "/gate")
import lint_repo as _lr

def gate_constants():
    return json.dumps({"skip_dirs": sorted(_lr.SKIP_DIRS), "max_bytes": _lr.MAX_BYTES,
                       "categories": _lr.CATEGORIES})

def gate_run(args):
    import browser_shim, gate_ruff
    browser_shim.configure("/work/gitdata.json", gate_ruff)
    out, err = io.StringIO(), io.StringIO()
    code = 0
    sys.argv = ["lint_repo.py", *args]
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            runpy.run_path("/gate/lint_repo.py", run_name="__main__")
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 2)
        except Exception:
            code = 3
            traceback.print_exc()
    return json.dumps({"code": code, "out": out.getvalue(), "err": err.getvalue(),
                       "notes": list(browser_shim.NOTES)})
`);
    const constants = JSON.parse(py.globals.get("gate_constants")());
    const pyVersion = py.runPython("import platform; platform.python_version()");
    return { py, ruff, constants, rulesHash, jsNotes, tools: `Python ${pyVersion} (Pyodide ${PYODIDE_VERSION}), ruff ${ruff.Workspace.version()}` };
  })();
  state.engines.catch(() => {
    state.engines = null; // allow a retry after a failed download
  });
  return state.engines;
}

// ------------------------------------------------------------ one check

function subjectOf(message) {
  return message.split(/\n[ \t]*\n/)[0].split("\n").map((l) => l.trim()).join(" ").trim();
}

function changedLines(patch) {
  return (patch || "").split("\n").filter((l) => (l.startsWith("+") || l.startsWith("-")) && !l.startsWith("+++") && !l.startsWith("---")).map((l) => l.slice(1));
}

async function runCheck(form) {
  requestsThisCheck = 0;
  const link = parseLink(form.repo);
  const lab = form.lab;
  if (!["de02", "de03", "de04", "de05"].includes(lab)) throw new GateError("Choose a lab.", "The lab decides which lab-specific rules run.");

  progress("Loading Python and ruff in your browser (the first time takes a little while)...");
  const enginesPromise = loadEngines();

  progress(`Reading ${link.owner}/${link.repo} from GitHub...`);
  let info;
  try {
    info = await api(`/repos/${link.owner}/${link.repo}`);
  } catch (e) {
    if (e.status === 404) {
      throw new GateError(
        `GitHub has no public repository called ${link.owner}/${link.repo}.`,
        "Check the spelling of the link. If the repository is private, this page cannot check it: use the Run workflow button in the de-submission-gate repository instead.",
      );
    }
    throw e;
  }
  if (info.private) {
    throw new GateError(`${info.full_name} is a private repository.`, "This page only checks public repositories. Use the Run workflow button in the de-submission-gate repository instead.");
  }
  const owner = info.owner.login;
  const repo = info.name;
  const ref = (form.branch || "").trim() || link.branch || info.default_branch;
  // A hex string of 7 to 40 characters is treated as a commit SHA (checked out on its own, like the workflow does).
  const detached = /^[0-9a-f]{7,40}$/i.test(ref) && ref !== info.default_branch;

  progress(`Reading the commit list of ${ref}...`);
  let log = [];
  for (let page = 1; log.length < LOG_COMMITS; page++) {
    let batch;
    try {
      batch = await api(`/repos/${owner}/${repo}/commits?sha=${encodeURIComponent(ref)}&per_page=100&page=${page}`);
    } catch (e) {
      if (e.status === 404 || e.status === 422) throw new GateError(`${owner}/${repo} has no branch or commit called ${ref}.`, "Check the branch box, or leave it empty to check the default branch.");
      if (e.status === 409) throw new GateError(`${owner}/${repo} is empty.`, "There are no commits to check yet.");
      throw e;
    }
    log = log.concat(batch);
    if (batch.length < 100) break;
  }
  if (!log.length) throw new GateError(`${owner}/${repo} has no commits on ${ref}.`);
  const sha = log[0].sha;

  progress("Reading the file list...");
  const tree = await api(`/repos/${owner}/${repo}/git/trees/${sha}?recursive=1`);
  if (tree.truncated) throw new GateError("This repository has too many files for GitHub to list in one go.", "Use the Run workflow button instead.");

  const engines = await enginesPromise;
  const { py, constants } = engines;
  const skip = new Set(constants.skip_dirs);
  const entries = tree.tree.filter((e) => !e.path.split("/").some((part) => skip.has(part)));
  const files = entries.filter((e) => e.type === "blob");

  py.runPython("import shutil; shutil.rmtree('/work', ignore_errors=True)");
  const root = "/work/repo";
  py.FS.mkdirTree(root + "/.git");
  for (const e of entries) if (e.type === "tree" || e.type === "commit") py.FS.mkdirTree(`${root}/${e.path}`);

  const notes = [];
  let done = 0;
  let stand_ins = 0;
  await pool(files, 8, async (e) => {
    const target = `${root}/${e.path}`;
    py.FS.mkdirTree(target.slice(0, target.lastIndexOf("/")));
    const wanted = e.size <= constants.max_bytes || (READ_ANY_SIZE.test(e.path) && e.size <= FETCH_CAP);
    if (wanted) {
      py.FS.writeFile(target, await raw(owner, repo, sha, e.path));
    } else {
      py.FS.writeFile(target, new Uint8Array(0));
      py.FS.truncate(target, Math.min(e.size, PLACEHOLDER_CAP));
      stand_ins += 1;
    }
    done += 1;
    if (done % 10 === 0 || done === files.length) progress(`Downloading files: ${done} of ${files.length}...`);
  });
  if (stand_ins) notes.push(`${stand_ins} large file(s) were not downloaded; an empty stand-in of the same size was used, so size and existence checks still work.`);

  progress("Reading recent changes for the history rule (GIT6)...");
  const history = [];
  for (const c of log.slice(0, HISTORY_COMMITS)) {
    const detail = await api(`/repos/${owner}/${repo}/commits/${c.sha}`);
    history.push({ short: c.sha.slice(0, 7), parents: c.parents.length, changed_lines: (detail.files || []).flatMap((f) => changedLines(f.patch)) });
  }

  const local = detached ? [info.default_branch] : [...new Set([info.default_branch, ref])];
  const merged_into = {};
  if (!detached && ref === "main" && info.default_branch !== "main") {
    const cmp = await api(`/repos/${owner}/${repo}/compare/main...${encodeURIComponent(info.default_branch)}`);
    merged_into[info.default_branch] = cmp.status === "identical" || cmp.status === "behind";
  }

  const byPath = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const gitData = {
    tracked: tree.tree.filter((e) => e.type === "blob" || e.type === "commit").map((e) => e.path).sort(byPath),
    modes: Object.fromEntries(files.map((e) => [e.path, e.mode])),
    log: log.slice(0, LOG_COMMITS).map((c) => ({ sha: c.sha, short: c.sha.slice(0, 7), subject: subjectOf(c.commit.message) })),
    history,
    branch: ref,
    detached,
    local_branches: local,
    merged_into,
  };
  py.FS.writeFile("/work/gitdata.json", JSON.stringify(gitData));

  progress("Running the rules...");
  await new Promise((r) => setTimeout(r, 30));
  const run = py.globals.get("gate_run");
  const text = JSON.parse(run(py.toPy([root, "--lab", lab])));
  const json = JSON.parse(run(py.toPy([root, "--lab", lab, "--json"])));

  const header = {
    Repository: `https://github.com/${owner}/${repo}`,
    "Commit checked": sha,
    "Commit date": formatUTC(new Date(log[0].commit.committer.date)),
    "Checked at": formatUTC(new Date()),
    Lab: lab,
    "Branch or commit asked for": `${ref} (${detached ? "commit" : "branch"})`,
    Tools: `${engines.tools}, checker in the browser`,
    "Rules file": `lint_repo.py, SHA-256 ${engines.rulesHash}`,
    "GitHub requests used": String(requestsThisCheck),
  };
  const allNotes = [...notes, ...engines.jsNotes, ...text.notes];
  return { header, text, json, notes: allNotes, categories: constants.categories, file: `lint-report-${owner}-${repo}-${sha.slice(0, 7)}.txt` };
}

function formatUTC(d) {
  return d.toISOString().replace("T", " ").replace(/\.\d+Z$/, " UTC");
}

// ------------------------------------------------------------ rendering (text only)

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else node.setAttribute(k, v);
  }
  for (const c of children) if (c !== null && c !== undefined) node.append(typeof c === "string" ? document.createTextNode(c) : c);
  return node;
}

function reportText(r) {
  const lines = Object.entries(r.header).map(([k, v]) => `${k}: ${v}`);
  for (const n of r.notes) lines.push(`Approximate: ${n}`);
  return lines.join("\n") + "\n" + r.text.out;
}

const APPROX = { GIT6: "approximate: recent commits only", R1: "evidence lines approximate" };

function render(r) {
  const out = $("report");
  out.replaceChildren();
  const head = el("dl", { class: "meta" });
  for (const [k, v] of Object.entries(r.header)) head.append(el("dt", {}, k), el("dd", {}, v));
  out.append(head);

  if (r.text.code === 2 || r.text.code === 3) {
    out.append(
      el("div", { class: "box error" },
        el("h2", {}, r.text.code === 2 ? "Setup error: the checker could not start" : "The checker stopped with an error"),
        el("p", {}, "This is not a failed check. No rules were run. The checker printed:"),
        el("pre", {}, (r.text.err || r.text.out || "(no message)").trim()),
      ),
    );
    $("actions").hidden = false;
    return;
  }

  const results = JSON.parse(r.json.out);
  const tally = { PASS: 0, FAIL: 0, WARN: 0, SKIP: 0 };
  for (const x of results) tally[x.status] += 1;
  out.append(
    el("p", { class: `verdict ${tally.FAIL ? "fail" : "pass"}` },
      `${tally.FAIL ? "FAILED" : "PASSED"}: ${tally.FAIL} fail, ${tally.WARN} warn, ${tally.PASS} pass, ${tally.SKIP} skip`),
  );
  if (r.notes.length) {
    const ul = el("ul");
    for (const n of r.notes) ul.append(el("li", {}, n));
    out.append(el("div", { class: "box note" }, el("h2", {}, "What is approximate in the browser"), ul));
  }

  r.categories.forEach((name, ci) => {
    const rows = results.filter((x) => x.category === ci);
    if (!rows.length) return;
    const sec = el("section", { class: "category" }, el("h2", {}, name));
    for (const x of rows) {
      const line = el("div", { class: "rule" },
        el("span", { class: `badge ${x.status.toLowerCase()}` }, x.status),
        el("span", { class: "rule-id" }, x.rule),
        el("span", { class: "rule-title" }, x.title),
        APPROX[x.rule] ? el("span", { class: "approx" }, APPROX[x.rule]) : null,
      );
      sec.append(line);
      if (x.evidence.length) {
        const shown = x.evidence.slice(0, 12);
        const pre = el("pre", { class: "evidence" }, shown.join("\n"));
        sec.append(pre);
        if (x.evidence.length > 12) {
          const more = el("details", { class: "more" }, el("summary", {}, `${x.evidence.length - 12} more line(s)`), el("pre", { class: "evidence" }, x.evidence.slice(12).join("\n")));
          sec.append(more);
        }
      }
    }
    out.append(sec);
  });

  const tail = r.text.out.trimEnd().split("\n").slice(-2);
  out.append(el("pre", { class: "summary-lines" }, tail.join("\n")));
  $("actions").hidden = false;
}

// ------------------------------------------------------------ page wiring

function progress(msg) {
  $("status").className = "status";
  $("status").textContent = msg;
}

function showError(e) {
  const box = $("status");
  box.className = "status box error";
  box.replaceChildren();
  if (e instanceof GateError) {
    box.append(el("strong", {}, e.title));
    if (e.detail) box.append(el("p", {}, e.detail));
  } else {
    box.append(el("strong", {}, "Something went wrong in the page."), el("p", {}, String(e && e.message ? e.message : e).slice(0, 300)));
  }
}

async function onSubmit(ev) {
  ev.preventDefault();
  if (state.busy) return;
  token = $("token").value.trim();
  const form = { repo: $("repo").value, lab: $("lab").value, branch: $("branch").value };
  state.busy = true;
  $("run").disabled = true;
  $("actions").hidden = true;
  $("report").replaceChildren();
  try {
    const r = await runCheck(form);
    state.report = r;
    render(r);
    const code = r.text.code;
    $("status").className = "status";
    $("status").textContent = code === 0 ? "Check finished: no rule failed." : code === 1 ? "Check finished: at least one rule failed." : "The checker could not run. See below.";
  } catch (e) {
    showError(e);
  } finally {
    state.busy = false;
    $("run").disabled = false;
  }
}

function setup() {
  $("check-form").addEventListener("submit", onSubmit);
  $("copy").addEventListener("click", async () => {
    if (!state.report) return;
    try {
      await navigator.clipboard.writeText(reportText(state.report));
      $("copy").textContent = "Copied";
      setTimeout(() => ($("copy").textContent = "Copy report"), 1500);
    } catch {
      $("copy").textContent = "Copy failed";
    }
  });
  $("download").addEventListener("click", () => {
    if (!state.report) return;
    const url = URL.createObjectURL(new Blob([reportText(state.report)], { type: "text/plain;charset=utf-8" }));
    const a = el("a", { href: url, download: state.report.file });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  $("versions").textContent = `Pyodide ${PYODIDE_VERSION} and ruff ${RUFF_VERSION}, loaded from cdn.jsdelivr.net. GIT6 searches the last ${HISTORY_COMMITS} commits.`;
  api("/rate_limit", { count: false }).catch(() => {}); // free call: shows the requests left
}

setup();
