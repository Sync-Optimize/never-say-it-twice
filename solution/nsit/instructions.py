"""The instruction files Claude reads, as people wrote them: CLAUDE.md files and .claude/rules/*.md.

From them the plugin derives
  * blocks: a written "never run `X`" / "don't edit `path`" / "use `A`, not `B`" is enforced, not just repeated;
  * stale lines: a line that points to a file or script that has gone (and where it went, if it moved).
Lines inside the plugin's own managed block are skipped here: those come from memory.json.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from . import conditions
from .matching import content_words, polarity_differs, similarity
from .util import git

BEGIN = "<!-- never-say-it-twice:begin"
END = "<!-- never-say-it-twice:end -->"

_KNOWN_PROGRAMS = set(
    """npm npx pnpm yarn bun deno node pip pip3 python python3 poetry pipenv uv pytest make git docker docker-compose
    kubectl helm terraform rails rake bundle cargo go gradle mvn psql mysql rm curl wget sed jest vitest tsc eslint
    prettier composer php mix flask django-admin alembic prisma supabase heroku gh aws gcloud firebase""".split()
)
_NEG_RE = re.compile(r"\b(never|don't|dont|do not|must not|mustn't|avoid|no longer|stop|not allowed to)\b", re.I)
_EDIT_VERB_RE = re.compile(r"\b(edit|touch|modify|change|write|delete|remove|rename|move|commit|update|refactor|reformat)\b", re.I)
_RUN_VERB_RE = re.compile(r"\b(run|use|call|execute|invoke|type|launch)\b", re.I)
_CLAUSE_END_RE = re.compile(r";|\.\s|\s[-–—]\s|,?\s+(?:use|run|prefer|instead|but|rather|always|only)\b", re.I)
_INSTEAD_RE = re.compile(r"\b(?:instead of|not|rather than|never)\s+`([^`]+)`", re.I)


def instruction_files(root):
    root = Path(root)
    files = []
    for name in ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md"):
        if (root / name).is_file():
            files.append(root / name)
    rules = root / ".claude" / "rules"
    if rules.is_dir():
        for f in sorted(rules.rglob("*.md")):
            if "nsit" not in f.relative_to(rules).parts:
                files.append(f)
    code, out = git(root, "ls-files", "-co", "--exclude-standard", "*CLAUDE.md")
    if code == 0:
        for p in out.splitlines()[:40]:
            f = root / p
            if f.is_file() and f not in files and p not in ("CLAUDE.md", ".claude/CLAUDE.md"):
                files.append(f)
    return files


def own_lines(path: Path):
    """(line number, line) for every line a person wrote: not our managed block, not frontmatter, not code fences."""
    try:
        lines = path.read_text(errors="ignore").splitlines()
    except Exception:
        return []
    out, in_block, in_fence, in_front = [], False, False, False
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if i == 1 and s == "---":
            in_front = True
            continue
        if in_front:
            if s == "---":
                in_front = False
            continue
        if s.startswith(BEGIN):
            in_block = True
            continue
        if s.startswith(END):
            in_block = False
            continue
        if s.startswith("```"):
            in_fence = not in_fence
            continue
        if in_block or in_fence or not s:
            continue
        out.append((i, line))
    return out


def _file_scope(path: Path, root: Path):
    """A rule in `src/api/CLAUDE.md` applies to `src/api/**`; in .claude/rules with `paths:`, to those."""
    root = Path(root)
    if path.name in ("CLAUDE.md", "CLAUDE.local.md") and path.parent not in (root, root / ".claude"):
        return [path.parent.relative_to(root).as_posix() + "/**"]
    if ".claude/rules" in path.as_posix():
        text = path.read_text(errors="ignore")
        m = re.match(r"---\s*\n(.*?)\n---", text, re.S)
        if m:
            globs = re.findall(r"^\s*-\s*[\"']?([^\"'\n]+)[\"']?\s*$", m.group(1), re.M)
            inline = re.search(r"^paths:\s*[\"']?([^\"'\n\[]+)[\"']?\s*$", m.group(1), re.M)
            if inline:
                globs += [g.strip() for g in inline.group(1).split(",")]
            return [g.strip() for g in globs if g.strip()]
    return []


def _program_ok(cmd: str) -> bool:
    first = cmd.strip().split()[0] if cmd.strip() else ""
    return bool(first) and (first in _KNOWN_PROGRAMS or bool(shutil.which(first)))


def line_blocks(line: str):
    """What one instruction line forbids: [("cmd"|"path", pattern)].
    "Never run `A` directly; use `B`" -> A.  "Use `pnpm`, not `npm`" -> npm.  "Don't edit `db/schema.sql`" -> that path."""
    out, seen = [], set()
    if not re.search(r"`[^`\n]+`", line):
        return out
    if re.search(r"\b(use|run|prefer|call)\b", line, re.I) or "instead of" in line.lower():
        for bad in _INSTEAD_RE.findall(line):
            if _program_ok(bad) and not conditions.looks_like_path(bad.split()[0]):
                out.append(("cmd", bad.strip()))
                seen.add(bad)
    m = _NEG_RE.search(line)
    if not m:
        return out
    after = line[m.end():]
    # only the clause the "never" belongs to
    first = re.search(r"`[^`\n]+`", after)
    if first:
        after = after[: first.end()] + _CLAUSE_END_RE.split(after[first.end():], 1)[0]
    for t in re.findall(r"`([^`\n]+)`", after):
        if t in seen:
            continue
        if conditions.looks_like_path(t) and _EDIT_VERB_RE.search(after.split("`")[0] + " " + line[: m.start()]):
            out.append(("path", t.strip().rstrip("/")))
        elif _program_ok(t) and (_RUN_VERB_RE.search(after.split("`")[0]) or after.lstrip().startswith("`")):
            out.append(("cmd", t.strip()))
    return out


def derived_blocks(root):
    """Blocks derived from written instructions: [{type: cmd|path, pattern, line, file, lineno, scope}]."""
    root = Path(root)
    out = []
    for f in instruction_files(root):
        scope = _file_scope(f, root)
        relf = f.relative_to(root).as_posix()
        for n, line in own_lines(f):
            for kind, pat in line_blocks(line):
                out.append({"type": kind, "pattern": pat, "line": line.strip(), "file": relf, "lineno": n, "scope": scope})
    return out


def stale_lines(root, limit=8):
    """Lines that point at a path, script or name in the code that existed before and is gone now."""
    root = Path(root)
    out = []
    for f in instruction_files(root):
        relf = f.relative_to(root).as_posix()
        for n, line in own_lines(f):
            for t in re.findall(r"`([^`\n]+)`", line):
                t = t.strip()
                sc = conditions.parse_script(t)
                if sc:
                    if conditions.script_exists(root, *sc) is False:
                        out.append({"file": relf, "lineno": n, "line": line.strip(), "missing": t, "moved_to": ""})
                    continue
                if conditions.looks_like_symbol(t) and not (root / t).exists():
                    name = conditions.symbol_name(t)
                    if not conditions.symbol_exists(root, name):
                        existed, renamed = conditions.find_symbol_change(root, name)
                        if existed:
                            out.append({"file": relf, "lineno": n, "line": line.strip(), "missing": name, "moved_to": renamed})
                    continue
                if not conditions.looks_like_path(t):
                    continue
                p = t.rstrip("/")
                while p.startswith("./"):
                    p = p[2:]
                if not p or (root / p).exists() or p.startswith(("~", "/")):
                    continue
                moved = conditions.find_move(root, p)
                if moved or conditions.existed_in_history(root, p):
                    out.append({"file": relf, "lineno": n, "line": line.strip(), "missing": p, "moved_to": moved})
            if len(out) >= limit:
                return out
    return out


def replace_line(root, needle: str, new_text: str = None):
    """Remove (or replace) one person-written line that contains `needle`. Returns (file, old line) or None."""
    root = Path(root)
    needle = needle.strip().lstrip("-* ").strip()
    if not needle:
        return None
    for f in instruction_files(root):
        lines = f.read_text(errors="ignore").splitlines(keepends=True)
        mine = {n for n, _ in own_lines(f)}
        for i, line in enumerate(lines, 1):
            if i in mine and needle in line:
                old = line.rstrip("\n")
                if new_text is None:
                    del lines[i - 1]
                else:
                    indent = re.match(r"\s*(?:[-*]\s+)?", old).group(0)
                    lines[i - 1] = indent + new_text.strip() + "\n"
                f.write_text("".join(lines))
                return (f.relative_to(root).as_posix(), old.strip())
    return None


def rewrite_command_line(root, failed: str, worked: str, rid: str, day: str, why: str = ""):
    """A written line that tells Claude to run `failed` is updated in place to `worked` (with a short note),
    instead of adding a lesson that contradicts it. Returns (file, old line) or None."""
    for m in lines_mentioning(root, failed, limit=5):
        if "`%s`" % failed in m["line"]:
            new_line = m["line"].lstrip("-* ").replace("`%s`" % failed, "`%s`" % worked)
            why = (why or "").strip().rstrip(".")
            why = ": " + (why[:100].rsplit(" ", 1)[0] + "…" if len(why) > 100 else why) if why and why != "not given" else ""
            new_line += " (was `%s`, which failed here on %s%s; see %s)" % (failed, day, why, rid)
            return replace_line(root, m["line"], new_line)
    return None


def lines_mentioning(root, token: str, limit=3):
    out = []
    for f in instruction_files(root):
        for n, line in own_lines(f):
            if "`%s`" % token in line or token in line:
                out.append({"file": f.relative_to(Path(root)).as_posix(), "lineno": n, "line": line.strip()})
                if len(out) >= limit:
                    return out
    return out


MAX_LINES = 200  # Anthropic's guidance: keep each CLAUDE.md under about 200 lines


def _statement(line: str) -> str:
    s = line.strip()
    s = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", s)
    return s


_CONTRAST_RE = re.compile(r"(?:[,;]\s*(?:but\s+)?not|\binstead of|\brather than)\s+`[^`]+`", re.I)


def _core(text: str) -> str:
    """'Use `pnpm`, not `yarn`' says to use pnpm: drop the contrast so it doesn't read as a negation."""
    return _CONTRAST_RE.sub("", text)


def tidy_report(root, rules=(), limit=6):
    """Long instruction files, and lines that say the same thing twice or contradict each other.

    Compares lines people wrote (in CLAUDE.md and .claude/rules) with each other and with kept rules.
    """
    root = Path(root)
    out = []
    items = []  # (label, text)
    for f in instruction_files(root):
        relf = f.relative_to(root).as_posix()
        try:
            total = len(f.read_text(errors="ignore").splitlines())
        except Exception:
            total = 0
        if total > MAX_LINES:
            out.append("%s is %d lines (keep it under %d): move lines that only matter in one folder into a folder rule"
                       " (`nsit remember --paths ... --replaces-line \"...\"`) and drop lines that no longer apply." % (relf, total, MAX_LINES))
        for n, line in own_lines(f)[:300]:
            st = _statement(line)
            if st.startswith("#") or st.startswith("<!--") or len(content_words(st)) < 3:
                continue
            items.append(("%s:%d" % (relf, n), st))
    for r in rules:
        if not r.get("keep_both") and r.get("kind") != "lesson":
            items.append((r["id"], r.get("text", "")))
    seen = set()
    for i, (la, a) in enumerate(items):
        for lb, b in items[i + 1:]:
            if la[0] == "R" and lb[0] == "R" and ":" not in la + lb:
                continue  # kept rules are deduplicated when they are added
            sim = similarity(a, b)
            if sim < 0.6 or (la, lb) in seen:
                continue
            seen.add((la, lb))
            if polarity_differs(_core(a), _core(b)):
                out.append("%s and %s contradict each other: \"%s\" vs \"%s\". Ask which one holds, then remove the other." % (la, lb, a[:100], b[:100]))
            elif sim >= 0.75:
                out.append("%s and %s say the same thing: \"%s\". Remove one (for a kept rule, `nsit remember ... --replaces-line \"<line>\"`)." % (la, lb, a[:100]))
            if len(out) >= limit:
                return out
    return out
