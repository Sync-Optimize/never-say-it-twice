"""Render memory.json into the files Claude reads, and the ledger people read.

  CLAUDE.md                 a short managed block: project-wide rules and lessons, one line each, with why/who/when
  .claude/rules/nsit/*.md   folder rules, with `paths:` frontmatter so Claude Code loads them only there
  .claude/nsit/MEMORY.md    the full ledger: every rule ever kept, ended and replaced ones included, with history

Rules that apply only to a kind of task or command are not written into any file Claude loads:
the hooks bring them up when that task or command comes.
"""
from __future__ import annotations

import re
from pathlib import Path

from .instructions import BEGIN, END
from .store import active, is_global, scope_text
from .util import mem_dir, write_text_if_changed

BLOCK_HEAD = BEGIN + " (kept by the never-say-it-twice plugin from memory.json; change it with `nsit`, not by hand) -->"


def _date(iso: str) -> str:
    return (iso or "")[:10]


def rule_line(r, with_scope=True) -> str:
    bits = [r["text"].rstrip()]
    if not bits[0].endswith((".", "!", "?")):
        bits[0] += "."
    bits.append("Why: %s" % r.get("why", "not given").rstrip(".") + ".")
    src = r.get("source", {}).get("type", "chat")
    if src == "failure":
        failed = (r.get("lesson") or {}).get("failed", "")
        bits.append(("Source: learned when `%s` failed here, %s." % (failed, _date(r.get("when")))) if failed
                    else "Source: a failed command, %s." % _date(r.get("when")))
    else:
        via = {"chat": "said in chat", "import": "moved from CLAUDE.md"}.get(src, src)
        bits.append("Source: %s, %s, %s." % (r.get("who", "unknown"), via, _date(r.get("when"))))
    if with_scope:
        bits.append("Applies: %s." % scope_text(r))
    if r.get("until"):
        bits.append("Until: %s." % " or ".join(c.get("desc", c.get("spec", "")) for c in r["until"]))
    if r.get("forbid", {}).get("commands") or r.get("forbid", {}).get("paths"):
        bits.append("Enforced: the plugin blocks it.")
    return "- %s `[%s]`" % (" ".join(bits), r["id"])


def claude_md_path(root) -> Path:
    root = Path(root)
    if (root / "CLAUDE.md").exists():
        return root / "CLAUDE.md"
    if (root / ".claude" / "CLAUDE.md").exists():
        return root / ".claude" / "CLAUDE.md"
    return root / "CLAUDE.md"


def _block(mem) -> str:
    rules = [r for r in active(mem) if is_global(r) and r["kind"] in ("rule", "decision")]
    # a lesson that already fixed a written line in place is not repeated here
    lessons = [r for r in active(mem, "lesson") if is_global(r) and not r.get("inline")]
    if not rules and not lessons:
        return ""
    out = [BLOCK_HEAD, "## Project memory", ""]
    if rules:
        out.append("Agreed rules and decisions:")
        out += [rule_line(r) for r in rules]
        out.append("")
    if lessons:
        out.append("How this project really works (learned from what went wrong):")
        out += [rule_line(r) for r in lessons]
        out.append("")
    out.append("Folder rules are in `.claude/rules/nsit/`; the full history, ended rules included, is in `.claude/nsit/MEMORY.md`.")
    out.append(END)
    return "\n".join(out)


def render_claude_md(root, mem) -> bool:
    path = claude_md_path(root)
    text = path.read_text() if path.exists() else ""
    block = _block(mem)
    pattern = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", re.S)
    if pattern.search(text):
        new = pattern.sub((block + "\n") if block else "", text)
        new = re.sub(r"\n{3,}$", "\n\n", new)
    elif block:
        new = (text.rstrip("\n") + "\n\n" if text.strip() else "") + block + "\n"
    else:
        return False
    if not new.strip() and not path.exists():
        return False
    return write_text_if_changed(path, new)


def _slug(globs) -> str:
    s = "-".join(globs)
    s = re.sub(r"\*\*|\*|\{|\}|,", "", s)
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return (s or "rules")[:60]


def render_rule_files(root, mem) -> bool:
    d = Path(root) / ".claude" / "rules" / "nsit"
    groups = {}
    for r in active(mem):
        paths = (r.get("scope") or {}).get("paths") or []
        if paths:
            groups.setdefault(tuple(sorted(paths)), []).append(r)
    changed = False
    wanted = set()
    for globs, rules in groups.items():
        name = _slug(globs) + ".md"
        wanted.add(name)
        lines = ["---", "paths:"] + ['  - "%s"' % g for g in globs] + ["---", ""]
        lines.append("<!-- kept by the never-say-it-twice plugin from .claude/nsit/memory.json; change it with `nsit`, not by hand -->")
        lines.append("# Rules for %s" % ", ".join("`%s`" % g for g in globs))
        lines.append("")
        lines += [rule_line(r) for r in rules]
        changed |= write_text_if_changed(d / name, "\n".join(lines) + "\n")
    if d.is_dir():
        for f in d.glob("*.md"):
            if f.name not in wanted:
                f.unlink()
                changed = True
        try:
            if not any(d.iterdir()):
                d.rmdir()
        except Exception:
            pass
    return changed


def render_ledger(root, mem) -> bool:
    if not mem["rules"] and not (Path(root) / ".claude" / "nsit" / "MEMORY.md").exists():
        return False
    out = ["# Project memory ledger", "",
           "Kept by the never-say-it-twice plugin. Every rule, decision and lesson it ever kept: who said it, when, why,",
           "where it applies, when it ends, and what happened to it. Source of truth: `memory.json` next to this file.", ""]
    groups = [("Active", [r for r in mem["rules"] if r.get("status") == "active"]),
              ("Ended", [r for r in mem["rules"] if r.get("status") == "ended"]),
              ("Replaced", [r for r in mem["rules"] if r.get("status") == "replaced"]),
              ("Forgotten", [r for r in mem["rules"] if r.get("status") == "forgotten"])]
    for title, rules in groups:
        if not rules:
            continue
        out += ["## %s" % title, ""]
        for r in rules:
            out.append("### %s · %s%s" % (r["id"], r["kind"], " · may be stale" if r.get("stale") else ""))
            out.append("")
            out.append("- **Rule:** %s" % r["text"])
            out.append("- **Why:** %s" % r.get("why", ""))
            out.append("- **Who:** %s" % r.get("who", ""))
            out.append("- **When:** %s" % r.get("when", ""))
            src = r.get("source", {})
            if src.get("quote"):
                out.append("- **Source:** %s: \"%s\"" % (src.get("type", "chat"), src["quote"]))
            out.append("- **Applies:** %s" % scope_text(r))
            if r.get("until"):
                out.append("- **Ends when:** %s" % " or ".join(c.get("desc", "") for c in r["until"]))
            fb = r.get("forbid", {})
            if fb.get("commands") or fb.get("paths"):
                out.append("- **Blocked:** %s" % ", ".join(["`%s`" % c for c in fb.get("commands", [])] + ["edits to `%s`" % p for p in fb.get("paths", [])]))
            if r.get("replaces"):
                out.append("- **Replaces:** %s" % ", ".join(r["replaces"]))
            if r.get("ended"):
                out.append("- **Ended:** %s: %s" % (r["ended"]["when"], r["ended"]["reason"]))
            st = r.get("stats") or {}
            out.append("- **Used:** shown %d, blocked %d%s" % (st.get("shown", 0), st.get("blocked", 0), (", last " + st["last_used"]) if st.get("last_used") else ""))
            hist = r.get("history") or []
            if len(hist) > 1:
                out.append("- **History:** " + "; ".join("%s %s" % (h["when"][:10], h["what"]) for h in hist[-6:]))
            out.append("")
    if len(out) <= 6:
        out.append("Nothing kept yet.")
    return write_text_if_changed(mem_dir(root) / "MEMORY.md", "\n".join(out).rstrip() + "\n")


def render_all(root, mem) -> bool:
    a = render_claude_md(root, mem)
    b = render_rule_files(root, mem)
    c = render_ledger(root, mem)
    return a or b or c
