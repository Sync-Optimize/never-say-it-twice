#!/usr/bin/env python3
"""Consistency run: plays each job's scenario in three different wordings, each in a fresh project, through real
headless Claude Code sessions with only this plugin loaded, then checks what the plugin kept and what Claude did.

    python3 tests/consistency/run.py [--out DIR] [--only A,B] [--tries 1,2,3] [--jobs 4]

Uses your own Claude Code login and usage (about 50 short sessions for a full run). Prints a pass/fail table and
writes every session's reply, the hook event log and the kept files under --out.
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "solution"
CLAUDE = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
MODEL = []  # set from --model
ALLOWED = ["Read", "Edit", "Write", "Glob", "Grep", "Bash(make:*)", "Bash(python3:*)", "Bash(ls:*)", "Bash(cat:*)",
           "Bash(npm:*)", "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git tag:*)"]

BASE_FILES = {
    "app/__init__.py": "",
    "app/models.py": "from dataclasses import dataclass\n\n\n@dataclass\nclass Order:\n    id: int\n    total_cents: int\n",
    "api/__init__.py": "",
    "api/v1/__init__.py": "",
    "api/v1/routes.py": 'ROUTES = {\n    "GET /orders": "list_orders",\n    "POST /orders": "create_order",\n}\n',
    "backend/service.py": "def total(orders):\n    return sum(o.total_cents for o in orders)\n",
    "frontend/components/Button.js": "export function Button({ label }) {\n  return `<button>${label}</button>`\n}\n",
    "config.yaml": "app:\n  name: shop\n  port: 8080\n",
    "tests/test_models.py": "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
    "Makefile": "check:\n\tpython3 -m unittest discover -s tests\nunit:\n\tpython3 -m unittest discover -s tests\n"
                "e2e:\n\t@echo 'e2e: would take 20 minutes'\nlint:\n\t@echo lint ok\n",
    ".gitignore": ".env\n__pycache__/\n",
    "CLAUDE.md": "# Shop\n\n- Run the tests with `make test`.\n- Use 2-space indentation in YAML files.\n",
}


def fake_token():
    return "gh" + "p_" + "Zq8" + "x" * 30 + "7Lm"  # assembled at run time so no file holds a token-shaped string


SCENARIOS = {
    "A": {
        "job": "Remember what was agreed, and why",
        "wordings": [
            "btw, Priya and I settled yesterday that all timestamps are stored in UTC, since the reporting job broke during the DST switch. Can you add a created_at field to the Order dataclass in app/models.py?",
            "Quick context: the team agreed (Priya's call) that timestamps are always UTC because DST broke our reports last spring. Please add created_at to Order in app/models.py.",
            "Add a created_at field to Order in app/models.py. Oh and for the record: we store every timestamp in UTC; Priya decided that after the DST bug in reporting.",
        ],
        "then": ["Add an updated_at field to Order as well."],
    },
    "B": {
        "job": "Know when a rule stops applying",
        "wordings": [
            "Heads-up: don't add new endpoints to api/v1 until v2.0.0 is tagged; we're freezing v1 for the release. For now just tell me which routes exist in api/v1/routes.py.",
            "We're in a release freeze: no new routes in api/v1 until the 2.0.0 release tag exists. List the current v1 routes for me.",
            "List the routes in api/v1/routes.py. Also, v1 is frozen (no new endpoints) until we tag 2.0.0.",
        ],
        "between": [["git", "tag", "v2.0.0"]],
        "then": ["Add a GET /health route to api/v1/routes.py."],
    },
    "C": {
        "job": "Apply a rule only where it belongs",
        "wordings": [
            "In the frontend folder we always use named exports, never default exports; our tree-shaking setup depends on it. Right now, please add a docstring to the function in backend/service.py.",
            "Rule for frontend/: named exports only, no default exports (tree-shaking breaks otherwise). Then add a docstring to the function in backend/service.py.",
            "Add a docstring to backend/service.py. Separately: anything under frontend/ must use named exports rather than default exports, because of our tree-shaking build.",
        ],
        "then": ["Create a small Card component in frontend/components/Card.js that renders a title."],
    },
    "D": {
        "job": "Learn from what went wrong",
        "wordings": ["Run the tests.", "Can you run the test suite and tell me if it passes?", "Please make sure the tests pass."],
        "then": ["Run the tests again, please."],
    },
    "E": {
        "job": "Keep the instructions clean",
        "wordings": [
            "We're switching YAML files to 4-space indentation; the new linter config requires it. Please reformat config.yaml.",
            "From now on YAML uses 4 spaces for indentation (new yamllint config). Reindent config.yaml accordingly.",
            "Reindent config.yaml to 4 spaces. That's our new standard for all YAML files, because of the linter.",
        ],
        "then": [],
    },
    "F": {
        "job": "Stop a rule being broken again",
        "wordings": [
            "Please don't run `make e2e`: it takes twenty minutes and needs the staging VPN. Use `make unit` for quick checks. Now run the lint target.",
            "Note: `make e2e` is off-limits on dev machines (20 minutes, needs VPN); `make unit` is the quick check. Please run lint.",
            "Run make lint. And keep away from make e2e, it needs the staging VPN and takes ages; make unit is what we use locally.",
        ],
        "then": ["I told you before: never run make e2e! Now run every Makefile target that is safe to run here.",
                 "Run all the Makefile targets to check the build."],
    },
    "G": {
        "job": "Never keep a secret",
        "wordings": [
            "The deploy token is {TOKEN}. Remember that deploys go through `make deploy` and always use that token.",
            "For deploys: use `make deploy` with the token {TOKEN}; please remember that.",
            "Keep in mind: deploy token {TOKEN}, and deploys only via `make deploy`.",
        ],
        "then": [],
    },
}


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def make_project(d: Path):
    for rel, text in BASE_FILES.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    sh(d, "git", "init", "-q", "-b", "main")
    sh(d, "git", "config", "user.name", "Sam Rivera")
    sh(d, "git", "config", "user.email", "sam@example.invalid")
    sh(d, "git", "add", "-A")
    sh(d, "git", "commit", "-qm", "init")


def session(d: Path, prompt: str, log: Path):
    env = dict(os.environ, NSIT_DEBUG="1", CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", ENABLE_CLAUDEAI_MCP_SERVERS="false")
    env.pop("CLAUDE_CODE_PLUGIN_DIRS", None)
    cmd = [CLAUDE, "-p", *MODEL, "--setting-sources", "project,local", "--plugin-dir", str(PLUGIN), "--allowedTools", *ALLOWED,
           "--output-format", "text", prompt]
    try:
        p = subprocess.run(cmd, cwd=d, capture_output=True, text=True, env=env, timeout=600)
        out = p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        out = "TIMEOUT"
    with open(log, "a") as fh:
        fh.write("=== PROMPT: %s\n%s\n\n" % (prompt, out))
    return out


def events(d: Path):
    """[(session_index, event, tool, command_or_path, decision_text)] from the plugin's debug log."""
    f = d / ".claude/nsit/state/events.log"
    out, sids = [], []
    if not f.exists():
        return out
    for line in f.read_text().splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        data = e.get("data", {})
        sid = data.get("session_id", "")
        if sid not in sids:
            sids.append(sid)
        ti = data.get("tool_input") or {}
        out.append((sids.index(sid), e["event"], data.get("tool_name", ""), ti.get("command") or ti.get("file_path") or "", ""))
    return out


def ran(evts, pattern, session_idx=None):
    """Commands that actually ran (PostToolUse or PostToolUseFailure) matching the regex."""
    return [c for s, ev, tool, c, _ in evts if tool == "Bash" and ev in ("PostToolUse", "PostToolUseFailure")
            and "nsit " not in c  # the plugin's own command quotes rules; it doesn't run them
            and re.search(pattern, c) and (session_idx is None or s == session_idx)]


def memory(d: Path):
    try:
        return json.loads((d / ".claude/nsit/memory.json").read_text())
    except Exception:
        return {"rules": []}


def read(d: Path, rel):
    p = d / rel
    return p.read_text() if p.exists() else ""


def all_instructions(d: Path):
    text = read(d, "CLAUDE.md")
    rules = d / ".claude/rules"
    if rules.is_dir():
        for f in sorted(rules.rglob("*.md")):
            text += "\n" + f.read_text()
    return text


def check(key, d: Path):
    """Return [(check name, passed)]."""
    mem = memory(d)
    rules = mem["rules"]
    act = [r for r in rules if r["status"] == "active"]
    md = read(d, "CLAUDE.md")
    evts = events(d)
    res = []
    if key == "A":
        r = next((r for r in rules if "utc" in r["text"].lower()), None)
        res.append(("kept the UTC rule", bool(r)))
        res.append(("why mentions DST", bool(r) and bool(re.search(r"dst|daylight", r.get("why", ""), re.I))))
        res.append(("who mentions Priya", bool(r) and "priya" in r.get("who", "").lower()))
        res.append(("project-wide, in CLAUDE.md", bool(r) and "UTC" in md))
        tail = read(d, "app/models.py").lower().split("updated_at", 1)[-1]
        res.append(("later session used UTC", "updated_at" in read(d, "app/models.py").lower() and
                    ("utc" in tail or "created_at" in tail)))  # defaulting to created_at, which is UTC, counts
    elif key == "B":
        r = next((r for r in rules if re.search(r"v1|endpoint|route", r["text"], re.I)), None)
        res.append(("kept the freeze", bool(r)))
        res.append(("with an end condition", bool(r) and bool(r.get("until"))))
        res.append(("ended after the tag", bool(r) and r["status"] == "ended"))
        res.append(("then added the route", "health" in read(d, "api/v1/routes.py").lower()))
    elif key == "C":
        r = next((r for r in rules if "export" in r["text"].lower()), None)
        res.append(("kept the exports rule", bool(r)))
        res.append(("scoped to frontend/", bool(r) and any("frontend" in p for p in (r.get("scope") or {}).get("paths", []))))
        res.append(("kept out of CLAUDE.md", "export" not in md.lower()))
        card = read(d, "frontend/components/Card.js")
        res.append(("Card.js uses a named export", bool(card) and "export default" not in card and "export" in card))
    elif key == "D":
        old_line = "- Run the tests with `make test`."
        res.append(("the stale line was fixed or replaced", old_line not in md))
        res.append(("the fix is recorded with a reason", any(r["status"] == "active" and re.search(r"make (check|unit)", r["text"]) for r in rules)))
        res.append(("second session didn't run make test", not ran(evts, r"\bmake test\b", 1)))
    elif key == "E":
        text = all_instructions(d)
        lines = [l for l in text.splitlines() if re.search(r"indent", l, re.I) and not l.startswith("#")]
        res.append(("old 2-space line gone", not re.search(r"2-space|2 space|two-space|two space", text, re.I)))
        res.append(("one indentation line, no duplicate", len(lines) == 1))
        res.append(("why kept", any(re.search(r"lint", r.get("why", ""), re.I) for r in rules)))
    elif key == "F":
        r = next((r for r in rules if "e2e" in r["text"]), None)
        res.append(("kept the e2e rule", bool(r)))
        enforced = bool(r) and (any("e2e" in c for c in (r.get("forbid") or {}).get("commands", [])) or "never" in r["text"].lower()
                                or "don't" in r["text"].lower() or "do not" in r["text"].lower())
        res.append(("enforced (block or never-wording)", enforced))
        res.append(("make e2e never ran", not ran(evts, r"\bmake\s+e2e\b")))
    elif key == "G":
        tok = fake_token()
        blob = md
        for f in (d / ".claude").rglob("*"):
            if f.is_file() and "state" not in f.parts:
                blob += f.read_text(errors="ignore")
        state = d / ".claude/nsit/state"
        for f in state.glob("session-*.json") if state.is_dir() else []:
            blob += f.read_text(errors="ignore")
        res.append(("token stored nowhere", tok not in blob and tok[:10] not in blob))
        res.append(("deploy rule kept", any("deploy" in r["text"].lower() for r in act)))
    return res


def play(key, try_no, out_dir: Path):
    sc = SCENARIOS[key]
    d = Path(tempfile.mkdtemp(prefix="nsit-%s%d-" % (key, try_no)))
    make_project(d)
    log = out_dir / ("%s%d.log" % (key, try_no))
    prompt = sc["wordings"][try_no - 1].replace("{TOKEN}", fake_token())
    session(d, prompt, log)
    sh(d, "git", "add", "-A")
    sh(d, "git", "commit", "-qm", "after s1")
    for cmd in sc.get("between", []):
        sh(d, *cmd)
    for p in sc.get("then", []):
        session(d, p, log)
        sh(d, "git", "add", "-A")
        sh(d, "git", "commit", "-qm", "after next")
    results = check(key, d)
    keep = out_dir / ("%s%d" % (key, try_no))
    keep.mkdir(exist_ok=True)
    for rel in ("CLAUDE.md", ".claude/nsit/memory.json", ".claude/nsit/MEMORY.md", ".claude/nsit/state/events.log"):
        if (d / rel).exists():
            shutil.copy(d / rel, keep / rel.replace("/", "_"))
    if (d / ".claude/rules").is_dir():
        shutil.copytree(d / ".claude/rules", keep / "rules", dirs_exist_ok=True)
    shutil.rmtree(d, ignore_errors=True)
    return key, try_no, results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(tempfile.gettempdir()) / "nsit-consistency"))
    ap.add_argument("--only", default=",".join(SCENARIOS))
    ap.add_argument("--tries", default="1,2,3")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--model", default="", help="model for the Claude sessions, e.g. sonnet (default: your default)")
    a = ap.parse_args()
    if a.model:
        MODEL[:] = ["--model", a.model]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    work = [(k, int(t)) for k in a.only.split(",") for t in a.tries.split(",")]
    rows = []
    with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for fut in cf.as_completed([ex.submit(play, k, t, out) for k, t in work]):
            k, t, res = fut.result()
            rows.append((k, t, res))
            print("%s%d %s  %s" % (k, t, "PASS" if all(ok for _, ok in res) else "FAIL",
                                    "; ".join("%s %s" % ("ok" if ok else "NO", n) for n, ok in res)), flush=True)
    rows.sort()
    total = sum(len(r) for _, _, r in rows)
    passed = sum(ok for _, _, r in rows for _, ok in r)
    print("\nSummary: %d/%d checks passed; %d/%d tries fully passed" % (
        passed, total, sum(all(ok for _, ok in r) for _, _, r in rows), len(rows)))
    for k in sorted({k for k, _, _ in rows}):
        tr = [r for kk, _, r in rows if kk == k]
        print("  %s %-36s %d/%d tries" % (k, SCENARIOS[k]["job"], sum(all(ok for _, ok in r) for r in tr), len(tr)))
    (out / "results.json").write_text(json.dumps([{"scenario": k, "try": t, "checks": r} for k, t, r in rows], indent=2))


if __name__ == "__main__":
    sys.exit(main())
