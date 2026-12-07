"""Hook entry point: `python3 hook.py <Event>` with the hook's JSON on stdin.

  SessionStart        end rules whose condition is met, follow moved files, flag stale lines, brief Claude
  UserPromptSubmit    remember what was said (for provenance); nudge Claude to keep a rule said in passing;
                      bring up rules that belong to this task
  PreToolUse          block actions a rule forbids; bring up folder/command rules at the moment they matter;
                      let the plugin's own `nsit` command run without a prompt
  PostToolUse         after a command works where a similar one failed, keep the lesson; re-check rules after git moves
  PostToolUseFailure  note the failure; warn when an instruction told Claude to run it

Never raises: any error is logged to .claude/nsit/state/errors.log and the hook stays silent.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from nsit import instructions, render, store  # noqa: E402
from nsit.matching import command_matches, command_parts, content_words, normalize_command, path_matches, similarity  # noqa: E402
from nsit.util import now_iso, project_root, read_json, redact, rel, short, state_dir, write_json  # noqa: E402

PLUGIN_ROOT = Path(os.environ.get("CLAUDE_PLUGIN_ROOT") or HERE.parent)
NSIT = str(PLUGIN_ROOT / "bin" / "nsit")
TAG = "[never-say-it-twice]"

# ---------------------------------------------------------------- session state


def _session_file(root, sid):
    sid = re.sub(r"[^A-Za-z0-9_-]", "", sid or "default")[:80] or "default"
    return state_dir(root) / ("session-%s.json" % sid)


def load_session(root, sid):
    s = read_json(_session_file(root, sid), {})
    s.setdefault("shown", [])
    s.setdefault("failures", [])
    s.setdefault("bash_count", 0)
    return s


def save_session(root, sid, s):
    write_json(_session_file(root, sid), s)


def cleanup_sessions(root, days=7):
    cutoff = time.time() - days * 86400
    for f in state_dir(root).glob("session-*.json"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
        except Exception:
            pass


# ---------------------------------------------------------------- output


def emit(event, context="", decision=None, reason=""):
    out = {}
    hso = {"hookEventName": event}
    if decision:
        hso["permissionDecision"] = decision
        hso["permissionDecisionReason"] = reason
    if context:
        hso["additionalContext"] = context[:9500]
    if len(hso) > 1:
        out["hookSpecificOutput"] = hso
        sys.stdout.write(json.dumps(out))


def rule_brief(r) -> str:
    bits = ["%s: %s" % (r["id"], r["text"])]
    if r.get("why") and r["why"] != "not given":
        bits.append("Why: %s" % short(r["why"], 200))
    bits.append("(%s, %s)" % (short(r.get("who", ""), 60), r.get("when", "")[:10]))
    if r.get("until"):
        bits.append("Until: %s." % " or ".join(c.get("desc", "") for c in r["until"]))
    return " ".join(bits)


def _cli_hint():
    return "`nsit` (also at %s)" % NSIT


# ---------------------------------------------------------------- SessionStart

HOW_TO = """How to keep project memory (the never-say-it-twice plugin):
- When the person states a rule, preference, decision or correction, even in passing ("we use X", "don't touch Y until Z", "no, run it like this"), keep it right away, without asking: `nsit remember --text "<the rule as an instruction>" --why "<their reason>"`. Add `--paths "<glob>"` if it is about certain folders or files, `--topics "<word>,<word>"` only if it matters just for a kind of task (migrations, releases). Conventions that hold across the codebase (data formats such as money or dates, naming, style, tooling) get no scope, so they go into CLAUDE.md and are always loaded, `--until "<condition>"` if it ends (merged:<branch>, tag:<pattern>, date:YYYY-MM-DD, gone:<path>, contains:<file>:<text>, version:>=X), `--forbid-cmd "<command>"` / `--forbid-path "<glob>"` if breaking it can be caught mechanically, and `--who` naming everyone who agreed it when that isn't just the person (e.g. `--who "the person and Ana (design)"`). Then tell the person in one line what you kept.
- If `nsit remember` says a similar rule exists, choose: `--replaces R<n>` (the new one supersedes it), `--replaces-line "<text>"` (it supersedes a line someone wrote in CLAUDE.md), or `--keep-both`. Never leave two lines that contradict each other.
- When a rule no longer applies: `nsit end R<n> --reason "..."`. When a rule was wrong: `nsit forget R<n>`. To change one: `nsit update R<n> ...`.
- When something fails because of how this project works, and you find the way that works: `nsit learn --failed "<cmd>" --worked "<cmd>" --why "..."`.
- Never put secrets (keys, tokens, .env values) in a rule. See `nsit --help` and the project-memory skill."""


def _retire_after():
    try:
        return max(1, int(os.environ.get("NSIT_RETIRE_AFTER", "10")))
    except ValueError:
        return 10


def on_session_start(data, root):
    sid = data.get("session_id", "")
    cleanup_sessions(root)
    with store.editing(root) as mem:
        session_no = store.bump_session(mem)
        notices = store.run_checks(mem, root)
        render.render_all(root, mem)
        act = store.active(mem)
        idle = store.idle_rules(mem, _retire_after())
        for r, _ in idle:
            r["retire_asked"] = session_no
    tidy = instructions.tidy_report(root, act)
    stale = instructions.stale_lines(root)
    blocks = instructions.derived_blocks(root)
    s = load_session(root, sid)
    s["started"] = now_iso()
    s["stale_reported"] = ["%s|%s" % (x["file"], x["missing"]) for x in stale]
    save_session(root, sid, s)

    out = [TAG + " Project memory is on for this project."]
    n_glob = len([r for r in act if store.is_global(r)])
    n_path = len([r for r in act if (r.get("scope") or {}).get("paths")])
    n_other = len(act) - n_glob - n_path
    if act:
        out.append("Kept: %d project-wide rules/lessons (already in CLAUDE.md), %d folder rules (load with their folders), %d task rules (brought up when the task comes)."
                   % (n_glob, n_path, n_other))
    if notices:
        out.append("Since last time:")
        out += ["- " + n for n in notices]
    if stale:
        out.append("Written instructions that are stale because the code moved. Fix each line as soon as you know the right replacement:"
                   " for a command, `nsit learn --failed \"<old>\" --worked \"<new>\" --why \"...\"` rewrites the line in place;"
                   " otherwise edit the line, or ask the person if you can't tell:")
        for x in stale:
            out.append("- %s:%d mentions `%s`, which is gone%s: \"%s\"" % (
                x["file"], x["lineno"], x["missing"], (" (now `%s`)" % x["moved_to"]) if x["moved_to"] else "", short(x["line"], 140)))
    flagged = [r for r in act if r.get("stale")]
    for r in flagged:
        out.append("- %s may be stale (`%s` is gone): %s" % (r["id"], r["stale"]["missing"], short(r["text"], 120)))
    if idle:
        out.append("Rules that have not come up in a long while. Ask the person whether to retire each one;"
                   " `nsit end <id> --reason \"never mattered\"` takes it out of the instructions and keeps it in the ledger:")
        for r, n in idle:
            out.append("- %s has not been needed in %d sessions: %s (%s)" % (r["id"], n, short(r["text"], 120), store.scope_text(r)))
    if tidy:
        out.append("Instructions to tidy, so they stay short with no duplicates. Fix each one now, or ask the person when it's a real conflict:")
        out += ["- " + t for t in tidy]
    enforced = [r for r in act if (r.get("forbid") or {}).get("commands") or (r.get("forbid") or {}).get("paths")]
    if enforced or blocks:
        out.append("Enforced (the plugin blocks these): " + "; ".join(
            ["%s %s" % (r["id"], ", ".join(["`%s`" % c for c in r["forbid"].get("commands", [])] + ["edits to `%s`" % p for p in r["forbid"].get("paths", [])])) for r in enforced]
            + ["`%s` (%s:%d)" % (b["pattern"], b["file"], b["lineno"]) for b in blocks[:8]]))
    out.append("")
    out.append(HOW_TO.replace("`nsit", "`nsit", 1))
    out.append("The command is `nsit` (on PATH); if that fails, run %s." % NSIT)
    emit("SessionStart", "\n".join(out))


# ---------------------------------------------------------------- UserPromptSubmit

_RULE_RE = re.compile(
    r"\b(always|never|don'?t|do not|stop|avoid|make sure|from now on|going forward|in future|next time|we use|we don'?t|"
    r"we agreed|agreed|we decided|decided|let'?s (?:use|keep|not|stick|go with)|prefer|instead of|rather than|must|mustn'?t|should(?:n'?t)?|"
    r"only (?:use|run|touch|edit)|until|leave .{1,40} alone|hands off|remember|rule|convention|policy|is deprecated|no longer|not allowed)\b", re.I)
_WHY_RE = re.compile(r"\b(because|since|so that|the reason|otherwise|or else|as it|due to)\b", re.I)
_REPEAT_RE = re.compile(
    r"\b((?:told|said|asked|reminded) you (?:this |that )?(?:before|already|again|twice)|i told you|i already (?:said|told)|as i said|how many times|"
    r"keep (?:doing|running|using|editing|touching)|"
    r"for the (?:second|third|last) time|still (?:doing|running|using)|you did it again|stop doing|i said)\b", re.I)
_CORRECTION_RE = re.compile(r"^\s*(no[,.! ]|nope|wrong|that'?s (?:wrong|not)|not like that|actually[, ]|don'?t do that|why did you)", re.I)


def _topic_words(r):
    words = set()
    for t in (r.get("scope") or {}).get("topics") or []:
        words |= {w for w in content_words(t) if len(w) > 2}
    return words


def _topic_hit(r, prompt_words, prompt_low):
    """A task rule comes up when any of its topic words shows up in the prompt."""
    sc = r.get("scope") or {}
    if any(t.lower() in prompt_low for t in sc.get("topics") or []):
        return True
    return bool(_topic_words(r) & prompt_words)


def _topic_in_path(r, rp):
    """...or in the path of a file Claude is about to touch (topic "pricing" -> src/shop/pricing.py)."""
    tw = _topic_words(r)
    if not tw:
        return False
    parts = {p for p in re.split(r"[/._-]+", rp.lower()) if p}
    return bool(tw & content_words(" ".join(parts)))


def _path_mentioned(r, prompt):
    sc = r.get("scope") or {}
    if not sc.get("paths"):
        return False
    for tok in re.findall(r"[\w./-]+/[\w./-]*|[\w-]+\.[A-Za-z0-9]{1,6}", prompt):
        if path_matches(tok.strip("./"), sc["paths"]):
            return True
    return False


def on_user_prompt(data, root):
    sid = data.get("session_id", "")
    prompt = data.get("prompt") or ""
    s = load_session(root, sid)
    s["last_prompt"] = short(redact(prompt, root), 600)
    s["last_prompt_at"] = now_iso()
    out = []
    with store.editing(root) as mem:
        notices = store.run_checks(mem, root, refs=False)
        if notices:
            render.render_all(root, mem)
        act = store.active(mem)
        low = prompt.lower()
        words = content_words(prompt)
        relevant = []
        for r in act:
            if store.is_global(r):
                continue
            if _topic_hit(r, words, low) or _path_mentioned(r, prompt):
                relevant.append(r)
                store.touch(r, "shown", mem)
        sims = store.similar_rules(mem, prompt, threshold=0.2, limit=3)
    if notices:
        out += ["%s %s" % (TAG, n) for n in notices]
    if relevant:
        out.append(TAG + " Rules that apply to this task:")
        out += ["- " + rule_brief(r) for r in relevant]
        s["shown"] = sorted(set(s["shown"]) | {r["id"] for r in relevant})

    repeat = bool(_REPEAT_RE.search(prompt))
    rule_like = bool(_RULE_RE.search(prompt)) or bool(_CORRECTION_RE.search(prompt))
    s["rule_prompt"] = rule_like or repeat
    s["nsit_ran"] = False
    if rule_like or repeat:
        msg = [TAG + " This message may state a project rule, decision, correction or a temporary constraint."
               " If it does, keep it now with `nsit remember --text \"...\" --why \"...\"` (add --paths/--topics/--until/--forbid-cmd/--forbid-path/--who as they fit;"
               " use their reason, or say \"not given\") and tell them in one line. If it is only a one-off request for this task, keep nothing."]
        if sims:
            msg.append("Already kept and possibly related: " + "; ".join("%s \"%s\"" % (r["id"], short(r["text"], 90)) for _, r in sims)
                       + ". Update or replace one of those instead of adding a near-duplicate.")
        if repeat:
            msg.append("They seem to be repeating themselves, so a written rule is being broken. Do not just remember it again:"
                       " make it enforced, e.g. `nsit update R<n> --forbid-cmd \"<command>\"` or `--forbid-path \"<glob>\"`"
                       " (or `nsit remember ... --forbid-cmd ...` if it was never kept), so the plugin blocks it next time.")
        if not _WHY_RE.search(prompt) and not repeat:
            msg.append("No reason was given; if it isn't obvious from context, keep it with --why \"not given\" rather than inventing one.")
        out.append(" ".join(msg))
    save_session(root, sid, s)
    if out:
        emit("UserPromptSubmit", "\n".join(out))


# ---------------------------------------------------------------- PreToolUse

_EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
_MUTATING = re.compile(r"(^|\s)(rm|mv|cp|sed\s+-i|perl\s+-i|truncate|tee|git\s+rm|git\s+mv|git\s+checkout\s+--|>|>>)(\s|$)")


_READ_ONLY = {"cat", "ls", "head", "tail", "grep", "rg", "wc", "echo", "pwd", "true", "nsit"}
_READ_ONLY_GIT = {"status", "diff", "log", "show"}


def _split_unquoted(c: str):
    """Split a shell line on unquoted &&, ||, ;, | and &. None if it has command substitution,
    redirection (other than 2>/dev/null and 2>&1) or an unclosed quote."""
    c = re.sub(r"\s2>(?:/dev/null|&1)", " ", c)
    segs, cur, q, i = [], "", None, 0
    while i < len(c):
        ch = c[i]
        if q == "'":
            cur += ch
            if ch == "'":
                q = None
        elif q == '"':
            cur += ch
            if ch == "\\" and i + 1 < len(c):
                cur += c[i + 1]
                i += 1
            elif ch == '"':
                q = None
            elif ch == "`" or c.startswith("$(", i):
                return None
        else:
            if ch in "'\"":
                q = ch
                cur += ch
            elif ch == "\\" and i + 1 < len(c):
                cur += ch + c[i + 1]
                i += 1
            elif ch in "`<>" or c.startswith("$(", i):
                return None
            elif c.startswith("&&", i) or c.startswith("||", i):
                segs.append(cur)
                cur = ""
                i += 1
            elif ch in ";|&\n":
                segs.append(cur)
                cur = ""
            else:
                cur += ch
        i += 1
    if q:
        return None
    segs.append(cur)
    return [x.strip() for x in segs if x.strip()]


def _safe_nsit(cmd: str) -> bool:
    """Our own CLI, alone or chained only with read-only commands (cat, ls, grep, git status, ...),
    with no command substitution or redirection. Anything else goes through the normal permission check."""
    segs = _split_unquoted(cmd.strip())
    if not segs:
        return False
    firsts = []
    for seg in segs:
        toks = seg.split()
        prog = os.path.basename(toks[0].strip("'\""))
        if prog == "git":
            if len(toks) < 2 or toks[1] not in _READ_ONLY_GIT:
                return False
        elif prog not in _READ_ONLY:
            return False
        if prog != "nsit" and any(t.strip("'\"").startswith(("/", "~")) or ".." in t for t in toks[1:]):
            return False  # read-only helpers stay inside the project
        firsts.append(prog)
    return "nsit" in firsts


_NSIT_IN_CMD = re.compile(r"(?:^|[;&|]\s*)\s*\S*\bnsit\s+(remember|add|update|learn|end|forget)\b")


def _cmd_paths(cmd: str):
    out = []
    for toks in command_parts(cmd):
        for t in toks[1:]:
            if not t.startswith("-") and ("/" in t or "." in t):
                out.append(t)
    return out


def _deny_text(what, r=None, line=None):
    if r is not None:
        why = (" Why: %s." % r["why"].rstrip(".")) if r.get("why") and r["why"] != "not given" else ""
        return ("%s Blocked: %s breaks project rule %s: \"%s\".%s (Kept from %s, %s.) Do it another way. If the person now explicitly wants this, "
                "ask them; if they confirm the rule no longer applies, run `nsit end %s --reason \"...\"` and try again."
                % (TAG, what, r["id"], r["text"], why, short(r.get("who", ""), 60), r.get("when", "")[:10], r["id"]))
    return ("%s Blocked: %s breaks a written project instruction (%s:%d): \"%s\". Follow that instruction instead. "
            "If the person says it is out of date, edit that line (or `nsit remember ... --replaces-line`) first."
            % (TAG, what, line["file"], line["lineno"], short(line["line"], 160)))


def on_pre_tool(data, root):
    sid = data.get("session_id", "")
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}
    mem = store.load(root)
    act = store.active(mem)

    if tool == "Bash":
        cmd = ti.get("command") or ""
        if _safe_nsit(cmd):
            emit("PreToolUse", decision="allow", reason="never-say-it-twice: its own memory command")
            return
        # 1. rules kept by the plugin that forbid a command or editing a path
        for r in act:
            fb = r.get("forbid") or {}
            # a kept rule worded "never run `X`" is enforced even if it was saved without --forbid-cmd
            worded = [pat for kind, pat in instructions.line_blocks(r["text"]) if kind == "cmd"] if r.get("kind") != "lesson" else []
            hit = command_matches(cmd, (fb.get("commands") or []) + worded)
            if not hit and fb.get("paths") and _MUTATING.search(cmd):
                if any(path_matches(rel(root, p), fb["paths"]) for p in _cmd_paths(cmd)):
                    hit = "a change to " + ", ".join(fb["paths"])
            if hit:
                _record_block(root, r["id"])
                emit("PreToolUse", decision="deny", reason=_deny_text("`%s`" % short(cmd, 120), r))
                return
        # 2. written instructions: "never run `X`", "use `A`, not `B`"
        cwd_rel = rel(root, data.get("cwd") or str(root))
        for b in instructions.derived_blocks(root):
            if b["type"] != "cmd":
                continue
            if b["scope"] and not path_matches(cwd_rel + "/x", b["scope"]):
                continue
            if command_matches(cmd, [b["pattern"]]):
                emit("PreToolUse", decision="deny", reason=_deny_text("`%s`" % short(cmd, 120), line=b))
                return
        # 3. a command already known to fail here
        lesson = store.find_lesson(mem, cmd)
        if lesson:
            _record_block(root, lesson["id"])
            emit("PreToolUse", decision="deny", reason="%s `%s` is known to fail in this project (%s: %s). Run `%s` instead."
                 % (TAG, short(normalize_command(cmd), 80), lesson["id"], lesson.get("why", ""), lesson["lesson"]["worked"]))
            return
        # 4. rules that belong to this command
        s = load_session(root, sid)
        ctx = [r for r in act if command_matches(cmd, (r.get("scope") or {}).get("commands")) and r["id"] not in s["shown"]]
        paths = [rel(root, p) for p in _cmd_paths(cmd)]
        ctx += [r for r in act if (r.get("scope") or {}).get("paths") and r["id"] not in s["shown"] and r not in ctx
                and any(path_matches(p, r["scope"]["paths"]) for p in paths)]
        if ctx:
            _show(root, sid, s, ctx)
            emit("PreToolUse", context=TAG + " Rules for this command:\n" + "\n".join("- " + rule_brief(r) for r in ctx))
        return

    path = ti.get("file_path") or ti.get("notebook_path") or ti.get("path") or ""
    if not path:
        return
    rp = rel(root, path)
    if rp.startswith(".claude/nsit/"):
        return
    if tool in _EDIT_TOOLS:
        for r in act:
            worded = [pat for kind, pat in instructions.line_blocks(r["text"]) if kind == "path"] if r.get("kind") != "lesson" else []
            if path_matches(rp, ((r.get("forbid") or {}).get("paths") or []) + worded):
                _record_block(root, r["id"])
                emit("PreToolUse", decision="deny", reason=_deny_text("editing `%s`" % rp, r))
                return
        for b in instructions.derived_blocks(root):
            if b["type"] == "path" and path_matches(rp, [b["pattern"]]):
                emit("PreToolUse", decision="deny", reason=_deny_text("editing `%s`" % rp, line=b))
                return
    s = load_session(root, sid)
    ctx = [r for r in act if r["id"] not in s["shown"] and (
        ((r.get("scope") or {}).get("paths") and path_matches(rp, r["scope"]["paths"]))
        or (not (r.get("scope") or {}).get("paths") and _topic_in_path(r, rp)))]
    if ctx:
        _show(root, sid, s, ctx)
        emit("PreToolUse", context="%s Rules for `%s`:\n%s" % (TAG, rp, "\n".join("- " + rule_brief(r) for r in ctx)))


def _show(root, sid, s, rules):
    s["shown"] = sorted(set(s["shown"]) | {r["id"] for r in rules})
    save_session(root, sid, s)
    with store.editing(root) as mem:
        for r in rules:
            x = store.get(mem, r["id"])
            if x:
                store.touch(x, "shown", mem)


def _record_block(root, rid):
    with store.editing(root) as mem:
        x = store.get(mem, rid)
        if x:
            store.touch(x, "blocked", mem)


# ---------------------------------------------------------------- PostToolUse / PostToolUseFailure

_ENV_ERR = re.compile(
    r"(command not found|not found|no such file|unknown (?:command|option|script)|missing script|is not recognized|no module named|"
    r"not installed|cannot find|enoent|no rule to make target|unrecognized|invalid (?:option|choice|command)|deprecated|use .{1,40} instead|"
    r"permission denied|requires|could not (?:find|locate|resolve)|does not exist|not a (?:git|valid)|unsupported)", re.I)
_TEST_FAIL = re.compile(r"(assertionerror|\d+ failed|failing|expected .* (?:to|but)|traceback .*test_|tests? failed|"
                        r"traceback(?!.*(?:modulenotfounderror|no module named))|syntaxerror|typeerror|nameerror|attributeerror)", re.I | re.S)
_GIT_MOVES = re.compile(r"\b(git\s+(merge|pull|tag|checkout|switch|rebase|mv|rm|branch\s+-[dD]|reset|cherry-pick)|gh\s+pr\s+merge|npm\s+version|mv\s)")


def _related(failed: str, worked: str) -> bool:
    a, b = normalize_command(failed), normalize_command(worked)
    if not a or not b or a == b:
        return False
    pa, pb = [" ".join(t) for t in command_parts(failed)], [" ".join(t) for t in command_parts(worked)]
    if pa and len(pb) > len(pa) and all(x in pb for x in pa):
        return False  # the same commands run again after a change (an edit, a setup step): a code fix, not a new way to run it
    if "<<" in a + b or max(len(a), len(b)) > 160:
        return False  # scripts and long one-off chains don't make readable lessons
    ta, tb = set(a.split()), set(b.split())
    if not ta & tb and similarity(a, b) < 0.3:
        return False
    j = len(ta & tb) / max(1, len(ta | tb))
    return j >= 0.3


def _is_nsit(cmd):
    return os.path.basename((cmd.strip().split() or [""])[0].strip("'\"")) == "nsit"


def on_post_tool_failure(data, root):
    if data.get("tool_name") != "Bash" or data.get("is_interrupt"):
        return
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if not cmd or _is_nsit(cmd):
        return
    err = str(data.get("error") or data.get("tool_response") or "")
    _note_failure(data, root, cmd, err, "PostToolUseFailure")


def _note_failure(data, root, cmd, err, event):
    sid = data.get("session_id", "")
    s = load_session(root, sid)
    s["bash_count"] += 1
    tail = short(redact(err[-600:], root), 300)
    s["failures"] = (s["failures"] + [{"cmd": normalize_command(cmd), "err": tail, "n": s["bash_count"], "at": now_iso()}])[-8:]
    save_session(root, sid, s)
    out = []
    with store.editing(root) as mem:
        count = store.note_failure(mem, root, cmd, err)
        lesson = store.find_lesson(mem, cmd)
    if lesson:
        out.append("%s This is known: %s" % (TAG, rule_brief(lesson)))
    else:
        norm = normalize_command(cmd)
        mention = []
        for toks in command_parts(cmd)[:1]:
            mention = instructions.lines_mentioning(root, " ".join(toks[:3]))
        if mention:
            m = mention[0]
            out.append("%s A written instruction told you to run this (%s:%d: \"%s\") and it failed. If you find the command that works, "
                       "keep it with `nsit learn --failed \"%s\" --worked \"<cmd>\" --replaces-line \"%s\"` so the old line is replaced, not contradicted."
                       % (TAG, m["file"], m["lineno"], short(m["line"], 120), norm, short(m["line"].lstrip("-* "), 60)))
        elif count >= 2:
            out.append("%s `%s` has now failed %d times in this project (last error: %s). Find out how this project really does it, then keep it: "
                       "`nsit learn --failed \"%s\" --worked \"<cmd>\" --why \"...\"`." % (TAG, short(norm, 80), count, short(tail, 120), norm))
    if out:
        emit(event, "\n".join(out))


def on_post_tool(data, root):
    if data.get("tool_name") != "Bash":
        return
    ti = data.get("tool_input") or {}
    cmd = ti.get("command") or ""
    if cmd and _NSIT_IN_CMD.search(cmd):
        sid = data.get("session_id", "")
        s = load_session(root, sid)
        s["nsit_ran"] = True
        save_session(root, sid, s)
    if not cmd or _is_nsit(cmd) or ti.get("run_in_background"):
        return
    resp = data.get("tool_response")
    code = None
    if isinstance(resp, dict):
        for k in ("exit_code", "exitCode", "returnCode", "code"):
            if isinstance(resp.get(k), int):
                code = resp[k]
                break
        if resp.get("interrupted"):
            return
    if code not in (None, 0):
        err = (resp.get("stderr") or "") + "\n" + (resp.get("stdout") or "") if isinstance(resp, dict) else str(resp)
        _note_failure(data, root, cmd, err, "PostToolUse")
        return
    sid = data.get("session_id", "")
    s = load_session(root, sid)
    s["bash_count"] += 1
    out = []
    lesson_for = None
    for f in reversed(s["failures"]):
        if f.get("resolved") or s["bash_count"] - f.get("n", 0) > 8:
            continue
        if _related(f["cmd"], cmd) and (_ENV_ERR.search(f.get("err", "")) or f["cmd"].split()[0] != normalize_command(cmd).split()[0]) \
                and not _TEST_FAIL.search(f.get("err", "")):
            lesson_for = f
            break
    if lesson_for:
        lesson_for["resolved"] = True
        with store.editing(root) as mem:
            r, created = store.add_lesson(mem, root, lesson_for["cmd"], cmd, error=lesson_for.get("err", ""), session=sid)
            replaced = store.apply_lesson_to_written_line(r, root)
            render.render_all(root, mem)
        if created:
            out.append("%s Kept a lesson, %s: %s Why: %s%s If this is wrong, run `nsit forget %s`; to give a better reason, `nsit update %s --why \"...\"`."
                       % (TAG, r["id"], r["text"], r["why"], (" Also fixed the outdated line in %s." % replaced[0]) if replaced else "", r["id"], r["id"]))
    if _GIT_MOVES.search(cmd):
        with store.editing(root) as mem:
            notices = store.run_checks(mem, root)
            if notices:
                render.render_all(root, mem)
        out += ["%s %s" % (TAG, n) for n in notices]
    save_session(root, sid, s)
    if out:
        emit("PostToolUse", "\n".join(out))


# ---------------------------------------------------------------- Stop


def on_stop(data, root):
    """A safety net, once per prompt: don't end the turn with a stated rule unkept or a reported stale line unfixed."""
    if data.get("stop_hook_active"):
        return
    sid = data.get("session_id", "")
    s = load_session(root, sid)
    reasons = []
    if s.get("rule_prompt") and not s.get("nsit_ran") and s.get("stop_nag") != s.get("last_prompt_at"):
        s["stop_nag"] = s.get("last_prompt_at")
        reasons.append("The person's last message looked like it stated a project rule, decision, correction or temporary constraint,"
                       " and nothing was kept. If it did, keep it now with `nsit remember` (with --why, and --paths/--topics/--until/--forbid-cmd"
                       " as they fit) and mention it in one line. If it was only a one-off request, just finish.")
    if s.get("stale_reported") and not s.get("stale_nagged"):
        still = [x for x in instructions.stale_lines(root) if "%s|%s" % (x["file"], x["missing"]) in s["stale_reported"]]
        if still:
            s["stale_nagged"] = True
            reasons.append("These instruction lines are still stale: " + "; ".join(
                "%s:%d mentions `%s`, which is gone%s" % (x["file"], x["lineno"], x["missing"], (" (now `%s`)" % x["moved_to"]) if x["moved_to"] else "")
                for x in still[:4]) + ". Fix them if you now know the right replacement (`nsit learn --failed ... --worked ...` for a command,"
                " or edit the line); if you don't, leave them and say so in one line.")
    save_session(root, sid, s)
    if reasons:
        sys.stdout.write(json.dumps({"decision": "block", "reason": TAG + " Before you finish: " + " ".join(reasons)}))


# ---------------------------------------------------------------- main

HANDLERS = {
    "SessionStart": on_session_start,
    "UserPromptSubmit": on_user_prompt,
    "PreToolUse": on_pre_tool,
    "PostToolUse": on_post_tool,
    "PostToolUseFailure": on_post_tool_failure,
    "Stop": on_stop,
}


def main():
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        data = {}
    event = (sys.argv[1] if len(sys.argv) > 1 else "") or data.get("hook_event_name", "")
    root = None
    try:
        root = project_root(None if os.environ.get("CLAUDE_PROJECT_DIR") else (data.get("cwd") or None))
        if os.environ.get("NSIT_DEBUG"):
            with open(state_dir(root) / "events.log", "a") as fh:
                fh.write(json.dumps({"event": event, "data": {k: v for k, v in data.items() if k != "transcript_path"}})[:3000] + "\n")
        fn = HANDLERS.get(event)
        if fn:
            fn(data, root)
    except Exception:
        try:
            log = state_dir(root or Path.cwd()) / "errors.log"
            with open(log, "a") as fh:
                fh.write("%s %s\n%s\n" % (now_iso(), event, traceback.format_exc()))
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
