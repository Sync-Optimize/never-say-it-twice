"""The project memory: one JSON file, `.claude/nsit/memory.json`, is the single source of truth.

Everything Claude reads (the block in CLAUDE.md, `.claude/rules/nsit/*.md`, the `.claude/nsit/MEMORY.md`
ledger) is rendered from it, so a rule is never written twice and an outdated one is replaced, not appended.
"""
from __future__ import annotations

import contextlib
import re
from pathlib import Path

from . import conditions
from .matching import content_words, normalize_command, polarity_differs, similarity
from .util import file_lock, mem_dir, now_iso, read_json, redact, run, short, today, write_json

KINDS = ("rule", "decision", "lesson")


def mem_path(root) -> Path:
    return mem_dir(root) / "memory.json"


def empty():
    return {"version": 1, "next_id": 1, "rules": [], "failures": {}}


def load(root) -> dict:
    mem = read_json(mem_path(root), None)
    if not isinstance(mem, dict) or "rules" not in mem:
        mem = empty()
    mem.setdefault("failures", {})
    mem.setdefault("next_id", 1 + max([int(r["id"][1:]) for r in mem["rules"] if r.get("id", "R0")[1:].isdigit()] or [0]))
    return mem


def save(root, mem) -> None:
    write_json(mem_path(root), mem)


@contextlib.contextmanager
def editing(root):
    """Load, let the caller change, save: under a lock so hooks and the CLI never clobber each other."""
    with file_lock(root):
        mem = load(root)
        before = repr(mem)
        yield mem
        if repr(mem) != before:
            save(root, mem)


def get(mem, rid: str):
    rid = (rid or "").strip().upper()
    for r in mem["rules"]:
        if r["id"] == rid:
            return r
    return None


def active(mem, kind=None):
    return [r for r in mem["rules"] if r.get("status") == "active" and (kind is None or r.get("kind") == kind)]


def default_who(root) -> str:
    code, name = run(["git", "config", "user.name"], root)
    return ("%s (the person working with Claude)" % name) if code == 0 and name else "the person working with Claude"


def scope_text(r) -> str:
    sc = r.get("scope") or {}
    bits = []
    if sc.get("paths"):
        bits.append("files " + ", ".join("`%s`" % p for p in sc["paths"]))
    if sc.get("commands"):
        bits.append("when running " + ", ".join("`%s`" % c for c in sc["commands"]))
    if sc.get("topics"):
        bits.append("tasks about " + ", ".join(sc["topics"]))
    return "; ".join(bits) if bits else "whole project"


def is_global(r) -> bool:
    sc = r.get("scope") or {}
    return not (sc.get("paths") or sc.get("topics") or sc.get("commands"))


# ---------------------------------------------------------------- similar / conflicting rules


def similar_rules(mem, text: str, scope=None, exclude=(), limit=3, threshold=0.25):
    out = []
    for r in active(mem):
        if r["id"] in exclude:
            continue
        s = similarity(text, r["text"])
        if s >= threshold:
            out.append((s, r))
    out.sort(key=lambda x: -x[0])
    return out[:limit]


# ---------------------------------------------------------------- adding and changing rules


def _clean(s, root):
    return redact((s or "").strip(), root)


def new_rule(mem, root, *, text, why="", who="", kind="rule", paths=(), topics=(), commands=(), until=(),
             forbid_cmd=(), forbid_path=(), source="", source_type="chat", session=""):
    rid = "R%d" % mem["next_id"]
    mem["next_id"] += 1
    when = now_iso()
    text = _clean(text, root)
    rule = {
        "id": rid,
        "kind": kind if kind in KINDS else "rule",
        "text": text,
        "why": _clean(why, root) or "not given",
        "who": _clean(who, root) or default_who(root),
        "when": when,
        "source": {"type": source_type, "quote": short(_clean(source, root), 400), "session": session},
        "scope": {"paths": [p for p in paths if p], "topics": [t.lower() for t in topics if t], "commands": [c for c in commands if c]},
        "until": [conditions.parse_until(u, root, when) for u in until if u],
        "forbid": {"commands": [c for c in forbid_cmd if c], "paths": [p for p in forbid_path if p]},
        "refs": [],
        "status": "active",
        "stats": {"shown": 0, "blocked": 0, "last_used": ""},
        "history": [{"when": when, "what": "created"}],
        "born_session": mem.get("sessions", 0),
    }
    rule["refs"] = conditions.extract_refs(text, root, rule["scope"]["paths"])
    mem["rules"].append(rule)
    return rule


def end_rule(rule, reason: str, status="ended"):
    rule["status"] = status
    rule["ended"] = {"when": now_iso(), "reason": reason}
    rule.setdefault("history", []).append({"when": now_iso(), "what": "%s: %s" % (status, reason)})


def touch(rule, what="shown", mem=None):
    st = rule.setdefault("stats", {"shown": 0, "blocked": 0, "last_used": ""})
    st[what] = st.get(what, 0) + 1
    st["last_used"] = today()
    if mem is not None:
        st["last_session"] = mem.get("sessions", 0)


# ---------------------------------------------------------------- retiring rules that never matter


def bump_session(mem) -> int:
    """Count sessions, so 'never mattered' means 'not needed in N sessions', not N days."""
    mem["sessions"] = mem.get("sessions", 0) + 1
    for r in mem["rules"]:
        r.setdefault("born_session", mem["sessions"])
    return mem["sessions"]


def idle_rules(mem, after: int):
    """Scoped rules that haven't come up for `after` sessions, not yet put to the person this round.

    Project-wide rules are in CLAUDE.md every session, so 'came up' can't be measured for them; lessons
    guard against a mistake that may simply not be repeated. Only folder, task and command rules qualify.
    """
    now = mem.get("sessions", 0)
    out = []
    for r in active(mem):
        if is_global(r) or r.get("kind") == "lesson":
            continue
        st = r.get("stats") or {}
        last = max(st.get("last_session", 0), r.get("born_session", now))
        asked = r.get("retire_asked", -10 ** 6)
        if now - last >= after and now - asked >= after:
            out.append((r, now - last))
    return out


# ---------------------------------------------------------------- lessons from failures


def find_lesson(mem, failed_cmd: str):
    norm = normalize_command(failed_cmd)
    for r in active(mem, "lesson"):
        if r.get("lesson", {}).get("failed_norm") == norm:
            return r
    return None


def add_lesson(mem, root, failed: str, worked: str, error: str = "", why: str = "", session: str = ""):
    failed_n, worked_n = normalize_command(failed), normalize_command(worked)
    existing = find_lesson(mem, failed)
    err = short(redact(error, root), 160)
    if existing:
        existing["lesson"]["worked"] = worked_n
        existing["text"] = "Run `%s`, not `%s`." % (worked_n, failed_n)
        existing.setdefault("history", []).append({"when": now_iso(), "what": "confirmed again"})
        return existing, False
    reason = why or ("`%s` failed in this project%s, and `%s` worked." % (failed_n, (" with: " + err) if err else "", worked_n))
    r = new_rule(mem, root, text="Run `%s`, not `%s`." % (worked_n, failed_n), why=reason,
                 who="learned by the plugin from a failed command", kind="lesson",
                 forbid_cmd=[], source=("failed: %s | worked: %s" % (failed_n, worked_n)), source_type="failure", session=session)
    r["lesson"] = {"failed": failed_n, "failed_norm": failed_n, "worked": worked_n, "error": err}
    return r, True


def _short_why(why: str) -> str:
    """'`x` failed in this project with: Exit code 1 npm ERR! uses pnpm' -> 'uses pnpm'."""
    why = re.sub(r"^`[^`]*` failed in this project with:\s*", "", why or "")
    why = re.sub(r"\bExit code \d+\s*", "", why)
    why = re.sub(r"\b(?:npm|yarn|pnpm) ERR!\s*", "", why)
    why = re.sub(r"(?:\(eval\)|zsh|bash|sh)(?::| line) ?\d+:\s*", "", why)
    return why.split(", and `")[0].strip()


def apply_lesson_to_written_line(rule, root):
    """If a person-written line says to run the failed command, fix that line in place. The lesson then stays
    out of the CLAUDE.md block (the fixed line already says it) but keeps its record, block and history."""
    from . import instructions  # local import: instructions imports nothing from here, but keep load order simple
    ls = rule.get("lesson") or {}
    if not ls.get("failed") or not ls.get("worked"):
        return None
    hit = instructions.rewrite_command_line(root, ls["failed"], ls["worked"], rule["id"], now_iso()[:10],
                                              _short_why(rule.get("why", "")))
    if hit:
        rule["inline"] = hit[0]
        rule.setdefault("history", []).append({"when": now_iso(), "what": "updated the written line in %s: %s" % hit})
    return hit


def note_failure(mem, root, cmd: str, error: str):
    """Count failures per command across sessions: a command that keeps failing becomes an instruction."""
    norm = normalize_command(cmd)
    if not norm:
        return 0
    f = mem["failures"].setdefault(norm, {"count": 0, "last_error": "", "last": ""})
    f["count"] += 1
    f["last_error"] = short(redact(error, root), 200)
    f["last"] = now_iso()
    # keep this table small
    if len(mem["failures"]) > 60:
        for k in sorted(mem["failures"], key=lambda k: mem["failures"][k].get("last", ""))[:20]:
            mem["failures"].pop(k, None)
    return f["count"]


# ---------------------------------------------------------------- checks: expiry and staleness


def run_checks(mem, root, refs=True):
    """End rules whose condition is met, follow moved paths, flag rules whose subject is gone.
    Returns a list of plain-language notices for Claude."""
    notices = []
    for r in active(mem):
        for cond in r.get("until") or []:
            met, why = conditions.evaluate(cond, root, r.get("when", ""))
            if met:
                end_rule(r, why)
                notices.append("%s ended: %s. It said: \"%s\". It no longer applies; it was taken out of the instructions."
                               % (r["id"], why, short(r["text"], 120)))
                break
        if r.get("status") != "active" or not refs:
            continue
        for ref in list(r.get("refs") or []):
            res = conditions.check_ref(ref, root)
            if not res:
                continue
            old, new = res["missing"], res["moved_to"]
            if new:
                r["text"] = r["text"].replace(old, new)
                sc = r.get("scope") or {}
                sc["paths"] = [p.replace(old, new, 1) if p.startswith(old) else p for p in sc.get("paths", [])]
                r["forbid"]["paths"] = [p.replace(old, new, 1) if p.startswith(old) else p for p in r["forbid"].get("paths", [])]
                ref["value"] = new
                verb = "was renamed to" if ref.get("type") == "symbol" else "moved to"
                r.setdefault("history", []).append({"when": now_iso(), "what": "updated: `%s` %s `%s`" % (old, verb, new)})
                r.pop("stale", None)
                notices.append("%s updated: `%s` %s `%s`, so the rule now points there." % (r["id"], old, verb, new))
            elif not r.get("stale"):
                r["stale"] = {"since": now_iso(), "missing": old}
                r.setdefault("history", []).append({"when": now_iso(), "what": "flagged stale: `%s` is gone" % old})
                notices.append("%s may be stale: it mentions `%s`, which no longer exists. Ask whether it still applies; "
                               "then `nsit update %s --text ...` or `nsit end %s --reason ...`." % (r["id"], old, r["id"], r["id"]))
    return notices
