"""Matching helpers: path globs, command patterns, and rough text similarity between rules."""
from __future__ import annotations

import re
import shlex
from functools import lru_cache

# ---------------------------------------------------------------- globs


@lru_cache(maxsize=512)
def glob_regex(glob: str):
    """Compile a gitignore-style glob (**, *, ?, {a,b}) into a regex over project-relative paths.
    A glob without wildcards also matches everything under it, so `src/legacy` covers `src/legacy/x.ts`."""
    g = glob.strip().lstrip("/")
    while g.startswith("./"):
        g = g[2:]
    if g.endswith("/"):
        g += "**"
    i, out = 0, ""
    while i < len(g):
        c = g[i]
        if g.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
            continue
        if g.startswith("**", i):
            out += ".*"
            i += 2
            continue
        if c == "*":
            out += "[^/]*"
        elif c == "?":
            out += "[^/]"
        elif c == "{":
            j = g.find("}", i)
            if j > i:
                out += "(?:" + "|".join(re.escape(x) for x in g[i + 1 : j].split(",")) + ")"
                i = j + 1
                continue
            out += re.escape(c)
        else:
            out += re.escape(c)
        i += 1
    if not any(ch in glob for ch in "*?{"):
        out += "(?:/.*)?"
    elif "/" not in g:
        # `*.sql` matches at any depth, like gitignore
        out = "(?:.*/)?" + out
    return re.compile("^" + out + "$")


def path_matches(path: str, globs) -> bool:
    p = path.lstrip("/")
    while p.startswith("./"):
        p = p[2:]
    return any(glob_regex(g).match(p) for g in (globs or []) if g)


def glob_base(glob: str) -> str:
    """The fixed folder part of a glob: `src/api/**/*.ts` -> `src/api`."""
    parts = []
    for part in glob.strip().lstrip("/").split("/"):
        if any(ch in part for ch in "*?{"):
            break
        parts.append(part)
    return "/".join(p for p in parts if p and p != ".")


# ---------------------------------------------------------------- commands

_SPLIT_RE = re.compile(r"\s*(?:&&|\|\||;|\||&|\n)\s*")
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\S*$")


def command_parts(cmd: str):
    """Split a shell line into simple commands, dropping `cd x`, env assignments and sudo."""
    parts = []
    for raw in _SPLIT_RE.split(cmd or ""):
        try:
            toks = shlex.split(raw, posix=True)
        except ValueError:
            toks = raw.split()
        while toks and (_ENV_ASSIGN_RE.match(toks[0]) or toks[0] in ("sudo", "command", "exec", "time", "env")):
            toks = toks[1:]
        if not toks or toks[0] == "cd":
            continue
        parts.append(toks)
    return parts


def normalize_command(cmd: str) -> str:
    return " && ".join(" ".join(t) for t in command_parts(cmd))


def literal_command_regex(prefix: str) -> str:
    """A regex that matches a command line which runs `prefix` (as a whole word sequence)."""
    words = prefix.strip().split()
    body = r"\s+".join(re.escape(w) for w in words)
    return r"(?:^|[;&|(`]\s*|\$\(\s*|\b(?:sudo|exec|env|time)\s+)" + body + r"(?=$|[\s;&|)`])"


def command_matches(cmd: str, patterns) -> str:
    """Return the first pattern that matches `cmd`, else ''.
    Patterns are literal command prefixes ("npm install"), or regexes written as "re:<regex>"."""
    norm = normalize_command(cmd)
    for p in patterns or []:
        if not p:
            continue
        if p.startswith("re:"):
            try:
                if re.search(p[3:], cmd) or re.search(p[3:], norm):
                    return p
            except re.error:
                continue
        else:
            rx = literal_command_regex(p)
            for target in (cmd, norm):
                if re.search(rx, target.strip()):
                    return p
            pw = p.split()
            for toks in command_parts(cmd):
                if " ".join(toks).startswith(p.strip() + " ") or " ".join(toks) == p.strip():
                    return p
                # `make e2e` also catches `make check e2e`; `git push --force` catches `git push origin main --force`
                if len(pw) > 1 and toks and toks[0] == pw[0] and _subsequence(pw[1:], toks[1:]):
                    return p
    return ""


def _subsequence(needle, hay) -> bool:
    it = iter(hay)
    return all(any(w == h for h in it) for w in needle)


# ---------------------------------------------------------------- text similarity

_STOP = set(
    """a an the and or but to of in on for with is are be been it its this that these those use using used
    do does we our you your should must please only from by as at so if then than when while into about
    all any each every there here which who what can could would will just also very really make sure
    always never not no don't dont do not avoid stop instead rather prefer""".split()
)
_NEG = re.compile(r"\b(never|not|no|don't|dont|do not|avoid|stop|without|instead of|rather than|mustn't|must not)\b", re.I)


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def content_words(text: str) -> set:
    words = re.findall(r"[a-z0-9_./@-]+", (text or "").lower())
    return {_stem(w.strip(".-")) for w in words if w.strip(".-") and w not in _STOP and len(w) > 1}


def similarity(a: str, b: str) -> float:
    wa, wb = content_words(a), content_words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def polarity_differs(a: str, b: str) -> bool:
    return bool(_NEG.search(a or "")) != bool(_NEG.search(b or ""))
