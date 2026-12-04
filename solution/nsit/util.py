"""Small helpers shared by the hooks and the CLI: paths, git, time, locking and secret redaction.

Plain Python 3.9 standard library only. No network calls anywhere in this plugin.
"""
from __future__ import annotations

import contextlib
import datetime
import fcntl
import json
import os
import re
import subprocess
from pathlib import Path

MEM_REL = Path(".claude") / "nsit"  # where the plugin keeps its own files inside a project


# ---------------------------------------------------------------- time

def now_iso() -> str:
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def today() -> str:
    return datetime.date.today().isoformat()


def parse_iso(s: str):
    try:
        return datetime.datetime.fromisoformat(s)
    except Exception:
        return None


# ---------------------------------------------------------------- processes and git

def run(cmd, cwd, timeout: float = 5.0):
    """Run a command without a shell. Returns (exit code, stdout stripped). Never raises."""
    try:
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip()
    except Exception:
        return 1, ""


def git(root, *args, timeout: float = 5.0):
    return run(["git", *args], root, timeout)


def project_root(start=None) -> Path:
    """The project the plugin works on: CLAUDE_PROJECT_DIR, else the git top level, else the folder."""
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env and Path(env).is_dir() and start is None:
        return Path(env).resolve()
    base = Path(start or os.getcwd())
    code, out = run(["git", "rev-parse", "--show-toplevel"], base)
    if code == 0 and out:
        return Path(out).resolve()
    return base.resolve()


def mem_dir(root: Path) -> Path:
    d = Path(root) / MEM_REL
    d.mkdir(parents=True, exist_ok=True)
    gi = d / ".gitignore"
    if not gi.exists():
        gi.write_text("# Per-session scratch of the never-say-it-twice plugin\nstate/\n")
    return d


def state_dir(root: Path) -> Path:
    d = mem_dir(root) / "state"
    d.mkdir(parents=True, exist_ok=True)
    return d


@contextlib.contextmanager
def file_lock(root: Path):
    """One writer at a time: hooks and the CLI can run at the same moment."""
    lock = state_dir(root) / ".lock"
    with open(lock, "a+") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX)
        except Exception:
            pass
        try:
            yield
        finally:
            try:
                fcntl.flock(fh, fcntl.LOCK_UN)
            except Exception:
                pass


def read_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def write_json(path: Path, data) -> None:
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def write_text_if_changed(path: Path, text: str) -> bool:
    path = Path(path)
    try:
        if path.exists() and path.read_text() == text:
            return False
    except Exception:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".nsit-tmp")
    tmp.write_text(text)
    os.replace(tmp, path)
    return True


def rel(root: Path, p: str) -> str:
    """A path relative to the project root, with forward slashes."""
    try:
        pp = Path(p)
        if pp.is_absolute():
            return pp.resolve().relative_to(Path(root).resolve()).as_posix()
        s = pp.as_posix()
        while s.startswith("./"):
            s = s[2:]
        return s
    except Exception:
        return str(p)


def short(text: str, n: int = 160) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


# ---------------------------------------------------------------- secrets

_TOKEN_PATTERNS = [
    r"sk-(?:ant-)?[A-Za-z0-9_-]{20,}",
    r"(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}",
    r"github_pat_[A-Za-z0-9_]{30,}",
    r"glpat-[A-Za-z0-9_-]{20,}",
    r"npm_[A-Za-z0-9]{30,}",
    r"AKIA[0-9A-Z]{16}",
    r"ASIA[0-9A-Z]{16}",
    r"AIza[0-9A-Za-z_-]{35}",
    r"xox[abprs]-[A-Za-z0-9-]{10,}",
    r"(?:sk|pk|rk)_(?:live|test)_[0-9A-Za-z]{16,}",
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",  # JWT
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)",
]
_TOKEN_RE = re.compile("|".join("(?:%s)" % p for p in _TOKEN_PATTERNS))
_URL_CRED_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@")
_BEARER_RE = re.compile(r"((?:[Bb]earer|[Bb]asic|[Tt]oken)\s+)[A-Za-z0-9._~+/-]{12,}=*")
_KV_RE = re.compile(
    r"(?i)\b([A-Z0-9_.-]*(?:secret|token|passw(?:or)?d|pwd|api[_-]?key|access[_-]?key|private[_-]?key|"
    r"client[_-]?secret|credential|auth[_-]?key|session[_-]?key|dsn)[A-Z0-9_.-]*)(\s*[:=]\s*)(['\"]?)([^\s'\"]{4,})(['\"]?)"
)
_ENTROPY_RE = re.compile(r"(?<![A-Za-z0-9+=_-])[A-Za-z0-9+=_-]{32,}(?![A-Za-z0-9+=_-])")
_PLACEHOLDER = "[secret removed]"

_env_cache: dict = {}


def _env_values(root) -> list:
    """Values found in the project's .env files, so they can be scrubbed wherever they show up.
    They are only held in memory for this one process and are never written anywhere."""
    if root is None:
        return []
    key = str(root)
    if key in _env_cache:
        return _env_cache[key]
    vals = []
    try:
        for f in Path(root).glob(".env*"):
            if f.name.endswith((".example", ".sample", ".template")) or not f.is_file():
                continue
            for line in f.read_text(errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                v = line.split("=", 1)[1].strip().strip("'\"")
                if len(v) >= 6 and v.lower() not in ("true", "false", "development", "production", "localhost"):
                    vals.append(v)
    except Exception:
        pass
    vals.sort(key=len, reverse=True)
    _env_cache[key] = vals
    return vals


def _looks_random(tok: str) -> bool:
    has_up = any(c.isupper() for c in tok)
    has_low = any(c.islower() for c in tok)
    has_dig = any(c.isdigit() for c in tok)
    return has_up and has_low and has_dig


def redact(text, root=None) -> str:
    """Remove anything that looks like a secret. Used on everything the plugin keeps."""
    if not text:
        return text
    s = str(text)
    for v in _env_values(root):
        s = s.replace(v, _PLACEHOLDER)
    s = _TOKEN_RE.sub(_PLACEHOLDER, s)
    s = _URL_CRED_RE.sub(lambda m: m.group(1) + _PLACEHOLDER + "@", s)
    s = _BEARER_RE.sub(lambda m: m.group(1) + _PLACEHOLDER, s)

    def kv(m):
        val = m.group(4)
        if val.startswith(("$", "<", "{", "[secret")) or val.lower() in ("none", "null", "true", "false", "redacted"):
            return m.group(0)
        return m.group(1) + m.group(2) + m.group(3) + _PLACEHOLDER + m.group(5)

    s = _KV_RE.sub(kv, s)
    s = _ENTROPY_RE.sub(lambda m: _PLACEHOLDER if _looks_random(m.group(0)) else m.group(0), s)
    return s


def has_secret(text, root=None) -> bool:
    return bool(text) and redact(text, root) != str(text)
