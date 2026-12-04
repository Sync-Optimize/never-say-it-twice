"""When a rule stops applying.

Two kinds of checks:
  * `until` conditions written with the rule: "merged:redesign", "tag:v2.*", "date:2026-12-20",
    "exists:path", "gone:path", "contains:CHANGELOG.md:## 2.0.0", "version:>=2.0.0", "cmd:<shell>".
  * references found in the rule text (paths, package scripts, make targets): when the code moves,
    the rule is updated to the new place, or flagged as stale if the thing is simply gone.
"""
from __future__ import annotations

import datetime
import json
import re
import subprocess
from pathlib import Path

from .matching import glob_base
from .util import git, parse_iso, read_json, short

UNTIL_HELP = (
    "merged:<branch>[->target] | tag:<pattern> | date:YYYY-MM-DD | exists:<path> | gone:<path> | "
    "contains:<file>:<text> | version:>=X.Y.Z | cmd:<shell command that succeeds when done>"
)


# ---------------------------------------------------------------- git helpers


def default_branch(root) -> str:
    for b in ("main", "master", "trunk"):
        if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + b)[0] == 0:
            return b
    code, out = git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if code == 0 and out:
        return out
    return git(root, "rev-parse", "--abbrev-ref", "HEAD")[1] or "HEAD"


def _ref_for_branch(root, branch: str) -> str:
    for ref in ("refs/heads/" + branch, "refs/remotes/origin/" + branch):
        if git(root, "rev-parse", "--verify", "-q", ref)[0] == 0:
            return ref
    return ""


def _tip(root, ref: str) -> str:
    return git(root, "rev-parse", ref)[1] if ref else ""


def _ahead(root, target: str, ref: str) -> int:
    code, out = git(root, "rev-list", "--count", target + ".." + ref)
    try:
        return int(out) if code == 0 else -1
    except ValueError:
        return -1


# ---------------------------------------------------------------- versions


def _project_version(root) -> str:
    root = Path(root)
    pj = read_json(root / "package.json", {})
    if isinstance(pj, dict) and pj.get("version"):
        return str(pj["version"])
    for name, rx in (("pyproject.toml", r'(?m)^version\s*=\s*"([^"]+)"'), ("Cargo.toml", r'(?m)^version\s*=\s*"([^"]+)"'),
                     ("setup.cfg", r"(?m)^version\s*=\s*(\S+)")):
        f = root / name
        if f.exists():
            m = re.search(rx, f.read_text(errors="ignore"))
            if m:
                return m.group(1)
    f = root / "VERSION"
    if f.exists():
        return f.read_text().strip()
    return ""


def _vtuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4]) or (0,)


def _cmp_version(have: str, op: str, want: str) -> bool:
    a, b = _vtuple(have), _vtuple(want)
    n = max(len(a), len(b))
    a, b = a + (0,) * (n - len(a)), b + (0,) * (n - len(b))
    return {">=": a >= b, ">": a > b, "==": a == b, "=": a == b, "<": a < b, "<=": a <= b}.get(op, a >= b)


# ---------------------------------------------------------------- until conditions


def parse_until(spec: str, root, when_iso: str = "") -> dict:
    """Turn "merged:redesign" into a condition, with a baseline taken now so that it can't end at once."""
    spec = (spec or "").strip()
    kind, _, value = spec.partition(":")
    kind = kind.strip().lower()
    value = value.strip()
    cond = {"type": kind, "value": value, "spec": spec}
    if kind == "merged":
        branch, _, target = value.partition("->")
        branch, target = branch.strip(), target.strip()
        cond.update(branch=branch, into=target)
        tgt = target or default_branch(root)
        ref = _ref_for_branch(root, branch)
        cond["baseline"] = {"exists": bool(ref), "tip": _tip(root, ref), "ahead": _ahead(root, tgt, ref) if ref else -1}
        cond["desc"] = "branch `%s` is merged into `%s`" % (branch, tgt)
    elif kind == "tag":
        code, out = git(root, "tag", "-l", value)
        cond["baseline"] = {"tags": out.split() if code == 0 else []}
        cond["desc"] = "a git tag matching `%s` exists" % value
    elif kind == "date":
        cond["desc"] = "the date reaches %s" % value
    elif kind == "exists":
        cond["desc"] = "`%s` exists" % value
    elif kind == "gone":
        cond["desc"] = "`%s` no longer exists" % value
    elif kind == "contains":
        f, _, text = value.partition(":")
        cond.update(file=f.strip(), text=text.strip())
        cond["desc"] = "`%s` mentions \"%s\"" % (f.strip(), text.strip())
    elif kind == "version":
        m = re.match(r"\s*(>=|<=|==|=|>|<)?\s*(\S+)", value)
        cond.update(op=(m.group(1) if m and m.group(1) else ">="), version=(m.group(2) if m else value))
        cond["desc"] = "the project version is %s %s" % (cond["op"], cond["version"])
    elif kind == "cmd":
        cond["desc"] = "`%s` succeeds" % value
    else:
        raise ValueError("unknown --until condition %r. Use one of: %s" % (spec, UNTIL_HELP))
    return cond


def evaluate(cond: dict, root, rule_when: str = ""):
    """Return (met, reason)."""
    root = Path(root)
    kind = cond.get("type")
    try:
        if kind == "merged":
            branch = cond.get("branch", "")
            target = cond.get("into") or default_branch(root)
            base = cond.get("baseline") or {}
            ref = _ref_for_branch(root, branch)
            if ref:
                ahead = _ahead(root, target, ref)
                tip = _tip(root, ref)
                if ahead > 0:
                    # remember that the branch had its own work, so "0 ahead" later means merged
                    cond["seen_ahead"] = True
                    cond["last_tip"] = tip
                if ahead == 0 and (base.get("ahead", 0) > 0 or cond.get("seen_ahead")):
                    return True, "branch `%s` was merged into `%s`" % (branch, target)
            else:
                last = cond.get("last_tip") or (base.get("tip") if base.get("ahead", 0) > 0 else "")
                if last and git(root, "merge-base", "--is-ancestor", last, target)[0] == 0:
                    return True, "branch `%s` was merged into `%s` and deleted" % (branch, target)
            since = []
            if rule_when:
                since = ["--since=" + rule_when]
            code, out = git(root, "log", target, "--merges", "--format=%h %s", "-n", "200", *since)
            if code == 0:
                for line in out.splitlines():
                    if re.search(r"(?<![\w/-])" + re.escape(branch) + r"(?![\w-])", line.split(" ", 1)[-1]):
                        return True, "merge commit %s on `%s`: %s" % (line.split(" ", 1)[0], target, short(line.split(" ", 1)[-1], 80))
            return False, ""
        if kind == "tag":
            code, out = git(root, "tag", "-l", cond.get("value", ""))
            new = [t for t in out.split() if t not in (cond.get("baseline") or {}).get("tags", [])] if code == 0 else []
            if new:
                return True, "tag `%s` now exists" % new[0]
            return False, ""
        if kind == "date":
            d = datetime.date.fromisoformat(cond["value"][:10])
            if datetime.date.today() >= d:
                return True, "the date %s has come" % d.isoformat()
            return False, ""
        if kind == "exists":
            if (root / cond["value"]).exists():
                return True, "`%s` now exists" % cond["value"]
            return False, ""
        if kind == "gone":
            if not (root / cond["value"]).exists():
                return True, "`%s` is gone" % cond["value"]
            return False, ""
        if kind == "contains":
            f = root / cond.get("file", "")
            if f.exists() and cond.get("text", "").lower() in f.read_text(errors="ignore").lower():
                return True, "`%s` now mentions \"%s\"" % (cond["file"], cond["text"])
            return False, ""
        if kind == "version":
            have = _project_version(root)
            if have and _cmp_version(have, cond.get("op", ">="), cond.get("version", "0")):
                return True, "the project version is now %s" % have
            return False, ""
        if kind == "cmd":
            try:
                p = subprocess.run(cond["value"], shell=True, cwd=str(root), capture_output=True, timeout=10)
                if p.returncode == 0:
                    return True, "`%s` now succeeds" % cond["value"]
            except Exception:
                pass
            return False, ""
    except Exception:
        return False, ""
    return False, ""


# ---------------------------------------------------------------- references in rule text

_RUNNERS = ("npm run", "pnpm run", "yarn run", "bun run", "npm", "pnpm", "yarn", "bun", "make", "just")
_NPM_BUILTINS = {"install", "i", "ci", "add", "remove", "uninstall", "exec", "dlx", "x", "init", "publish", "update", "upgrade", "link", "audit", "outdated", "version", "why", "ls", "list", "create", "pack"}


def _scripts(root):
    pj = read_json(Path(root) / "package.json", None)
    if isinstance(pj, dict) and isinstance(pj.get("scripts"), dict):
        return set(pj["scripts"].keys())
    return None


def _make_targets(root, name="Makefile"):
    f = Path(root) / name
    if not f.exists():
        return None
    return set(re.findall(r"(?m)^([A-Za-z0-9_.-]+)\s*:(?!=)", f.read_text(errors="ignore")))


def parse_script(token: str):
    """`npm run build` -> ("npm", "build"); `make test` -> ("make", "test"). Else None."""
    t = token.strip()
    for r in _RUNNERS:
        if t.startswith(r + " "):
            rest = t[len(r):].split()
            if not rest:
                return None
            name = rest[0]
            if r in ("npm", "pnpm", "yarn", "bun") and name in _NPM_BUILTINS:
                return None
            if name.startswith("-"):
                return None
            return (r.split()[0], name)
    return None


def script_exists(root, runner: str, name: str):
    """True/False when we can tell, None when the project has no such runner file."""
    if runner in ("npm", "pnpm", "yarn", "bun"):
        s = _scripts(root)
        if s is None:
            return None
        return name in s or (runner != "npm" and name in ("test", "start") and name in s)
    if runner == "make":
        t = _make_targets(root)
        return None if t is None else name in t
    if runner == "just":
        t = _make_targets(root, "justfile") or _make_targets(root, "Justfile")
        return None if t is None else name in t
    return None


def looks_like_path(tok: str) -> bool:
    t = tok.strip()
    if not t or " " in t or len(t) > 200 or t.startswith(("-", "http://", "https://", "$")):
        return False
    if any(ch in t for ch in "*?{}<>|;=()"):
        return False
    return "/" in t or bool(re.search(r"\.[A-Za-z0-9]{1,8}$", t))


def extract_refs(text: str, root, path_globs=()):
    """Things the rule depends on that exist right now: if they later vanish, the rule may be stale."""
    root = Path(root)
    refs, seen = [], set()
    for tok in re.findall(r"`([^`\n]+)`", text or ""):
        t = tok.strip()
        sc = parse_script(t)
        if sc:
            if script_exists(root, *sc) and t not in seen:
                refs.append({"type": "script", "value": t, "runner": sc[0], "name": sc[1]})
                seen.add(t)
            continue
        if looks_like_path(t):
            p = t.rstrip("/")
            while p.startswith("./"):
                p = p[2:]
            if p and (root / p).exists() and p not in seen:
                refs.append({"type": "path", "value": p})
                seen.add(p)
    for g in path_globs or ():
        b = glob_base(g)
        if b and (root / b).exists() and b not in seen:
            refs.append({"type": "path", "value": b, "from_scope": True})
            seen.add(b)
    return refs


def find_move(root, old: str) -> str:
    """Where did `old` go? Looks at staged renames, recent commits, then a unique file of the same name."""
    root = Path(root)
    old = old.rstrip("/")
    code, out = git(root, "status", "--porcelain")
    if code == 0:
        for line in out.splitlines():
            if line[:1] == "R" and " -> " in line:
                a, b = line[3:].split(" -> ", 1)
                a, b = a.strip().strip('"'), b.strip().strip('"')
                if a == old:
                    return b
                if a.startswith(old + "/") and b.endswith(a[len(old):]):
                    return b[: len(b) - len(a) + len(old)]
    code, out = git(root, "log", "--name-status", "-M", "--diff-filter=R", "--format=", "-n", "300", timeout=8)
    if code == 0:
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                a, b = parts[1], parts[2]
                if a == old:
                    return b
                if a.startswith(old + "/") and b.endswith(a[len(old):]):
                    return b[: len(b) - len(a) + len(old)]
    base = old.rsplit("/", 1)[-1]
    if "." in base:  # files only: folder names are too often reused
        code, out = git(root, "ls-files", "-co", "--exclude-standard")
        if code == 0:
            hits = [p for p in out.splitlines() if p.rsplit("/", 1)[-1] == base]
            if len(hits) == 1:
                return hits[0]
    return ""


def existed_in_history(root, path: str) -> bool:
    code, out = git(root, "log", "--all", "-1", "--format=%h", "--", path, timeout=5)
    return code == 0 and bool(out)


def check_ref(ref: dict, root):
    """None when the reference still holds. Else {"missing": ..., "moved_to": ... or ""}."""
    root = Path(root)
    if ref.get("type") == "path":
        if (root / ref["value"]).exists():
            return None
        return {"missing": ref["value"], "moved_to": find_move(root, ref["value"])}
    if ref.get("type") == "script":
        ok = script_exists(root, ref["runner"], ref["name"])
        if ok is False or ok is None:
            return {"missing": ref["value"], "moved_to": ""}
    return None
