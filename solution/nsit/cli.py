"""`nsit`: the command Claude (or a person) uses to keep, change and end project rules.

    nsit remember --text "..." --why "..." [--paths G] [--topics T] [--until COND] [--forbid-cmd C] [--replaces R3]
    nsit learn --failed "npm test" --worked "pnpm test" [--why "..."]
    nsit update R3 [--text ...] [--why ...] [--forbid-cmd ...] ...
    nsit end R3 --reason "..."        nsit forget R3 --reason "..."
    nsit list [--all]   nsit show R3   nsit check   nsit review   nsit render
"""
from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path

from . import conditions, instructions, render, store
from .matching import polarity_differs, similarity
from .util import has_secret, now_iso, parse_iso, project_root, read_json, short, state_dir

# exit codes
OK, USAGE, NOT_FOUND, NEEDS_CHOICE = 0, 2, 4, 3


def _split(values):
    out = []
    for v in values or []:
        out += [x.strip() for x in v.split(",") if x.strip()]
    return out


def _recent_prompt(root):
    """The person's latest message in the newest session, so a rule records what was actually said."""
    best = None
    for f in state_dir(root).glob("session-*.json"):
        s = read_json(f, {})
        t = parse_iso(s.get("last_prompt_at", ""))
        if t and (best is None or t > best[0]):
            best = (t, s, f.stem[len("session-"):])
    if not best:
        return "", ""
    return best[1].get("last_prompt", ""), best[2]


def _where(r) -> str:
    if r["status"] != "active":
        return "kept in the ledger only (.claude/nsit/MEMORY.md)"
    sc = r.get("scope") or {}
    if sc.get("paths"):
        return ".claude/rules/nsit/ (loads only for %s)" % ", ".join(sc["paths"])
    if sc.get("topics") or sc.get("commands"):
        return "not in any always-loaded file; the plugin brings it up for %s" % store.scope_text(r)
    return "the managed block in %s" % render.claude_md_path(Path(".")).name


def _print_rule(r, verbose=False):
    flag = " (may be stale)" if r.get("stale") else ""
    print("%s [%s, %s]%s %s" % (r["id"], r["kind"], r["status"], flag, r["text"]))
    if verbose:
        print("   why:     %s" % r.get("why"))
        print("   who:     %s, %s" % (r.get("who"), r.get("when")))
        print("   applies: %s" % store.scope_text(r))
        if r.get("until"):
            print("   until:   %s" % " or ".join(c.get("desc", "") for c in r["until"]))
        fb = r.get("forbid") or {}
        if fb.get("commands") or fb.get("paths"):
            print("   blocks:  %s" % ", ".join(fb.get("commands", []) + ["edit " + p for p in fb.get("paths", [])]))
        if r.get("ended"):
            print("   ended:   %s (%s)" % (r["ended"]["reason"], r["ended"]["when"]))


def _conflicts(mem, root, text, exclude=()):
    sims = store.similar_rules(mem, text, exclude=exclude, threshold=0.3)
    lines = []
    for f in instructions.instruction_files(root):
        for n, line in instructions.own_lines(f):
            s = similarity(text, line)
            if s >= 0.3:
                lines.append((s, f.relative_to(root).as_posix(), n, line.strip()))
    lines.sort(key=lambda x: -x[0])
    return sims, lines[:3]


def cmd_remember(a, root):
    text = (a.text or "").strip()
    if not text:
        print("nsit remember: --text is required (the rule, written as an instruction).")
        return USAGE
    for u in a.until or []:
        try:
            conditions.parse_until(u, root)
        except ValueError as e:
            print("nsit remember: %s" % e)
            return USAGE
    secret = has_secret(text, root) or has_secret(a.why, root)
    with store.editing(root) as mem:
        replaces = [x.upper() for x in _split(a.replaces)]
        missing = [x for x in replaces if not store.get(mem, x)]
        if missing:
            print("nsit remember: no rule %s. See `nsit list`." % ", ".join(missing))
            return NOT_FOUND
        if not replaces and not a.keep_both and not a.replaces_line:
            sims, lines = _conflicts(mem, root, text)
            same = [r for s, r in sims if s >= 0.85 and not polarity_differs(text, r["text"])]
            if same:
                r = same[0]
                if a.why and r.get("why") in ("", "not given"):
                    r["why"] = a.why
                _merge_scope(r, a, root)
                r["history"].append({"when": now_iso(), "what": "said again"})
                render.render_all(root, mem)
                print("Already kept as %s: %s\nUpdated it (said again%s). Where: %s" % (r["id"], r["text"], ", scope/conditions merged" if (a.paths or a.until or a.forbid_cmd or a.forbid_path) else "", _where(r)))
                print("If they repeated it because it was broken, block it: nsit update %s --forbid-cmd '<command>' or --forbid-path '<glob>'." % r["id"])
                return OK
            if sims or lines:
                print("Not kept yet: this is close to what is already written. Decide, then run again with one of:")
                for s, r in sims:
                    print("  --replaces %s    replaces: %s" % (r["id"], short(r["text"], 110)))
                for s, f, n, line in lines:
                    print("  --replaces-line %s    replaces %s:%d: %s" % (json.dumps(short(line.lstrip('-* '), 60) if len(line) > 60 else line.lstrip('-* ')), f, n, short(line, 100)))
                print("  --keep-both    if they are different rules and both stay")
                return NEEDS_CHOICE
        quote = a.quote
        session = ""
        if quote is None:
            quote, session = _recent_prompt(root)
        r = store.new_rule(mem, root, text=text, why=a.why or "", who=a.who or "", kind=a.kind,
                           paths=_split(a.paths), topics=_split(a.topics), commands=_split(a.commands), until=a.until or [],
                           forbid_cmd=a.forbid_cmd or [], forbid_path=_split(a.forbid_path), source=quote or "", session=session)
        notes = []
        for rid in replaces:
            old = store.get(mem, rid)
            store.end_rule(old, "replaced by %s" % r["id"], status="replaced")
            notes.append("%s replaced (%s)" % (rid, short(old["text"], 80)))
        if replaces:
            r["replaces"] = replaces
        if a.keep_both:
            r["keep_both"] = True
        for needle in a.replaces_line or []:
            hit = instructions.replace_line(root, needle)
            if hit:
                r["history"].append({"when": now_iso(), "what": "replaced the line in %s: %s" % hit})
                r.setdefault("replaces", []).append("%s: %s" % hit)
                notes.append("removed the old line from %s: %s" % (hit[0], short(hit[1], 90)))
            else:
                notes.append("no written line contains %r; nothing removed" % needle)
        for cond in r["until"]:
            met, why = conditions.evaluate(cond, root, "")
            if met:
                notes.append("warning: the end condition is already true now (%s); check --until" % why)
        render.render_all(root, mem)
    print("Kept %s: %s" % (r["id"], r["text"]))
    print("Why: %s | Who: %s | Applies: %s%s" % (r["why"], r["who"], store.scope_text(r),
                                                 (" | Until: " + " or ".join(c["desc"] for c in r["until"])) if r["until"] else ""))
    if r["forbid"]["commands"] or r["forbid"]["paths"]:
        print("Enforced: the plugin will block %s." % ", ".join(r["forbid"]["commands"] + ["edits to " + p for p in r["forbid"]["paths"]]))
    print("Where: %s" % _where(r))
    if r["why"] == "not given":
        print("No reason kept. When the moment allows, ask the person why in one short question, then add it: "
              "`nsit update %s --why \"<their reason>\"`. A rule with its reason is followed better." % r["id"])
    if secret:
        print("Note: something that looked like a secret was removed before saving.")
    for n in notes:
        print("Also: %s" % n)
    return OK


def _merge_scope(r, a, root):
    sc = r.setdefault("scope", {"paths": [], "topics": [], "commands": []})
    for key, vals in (("paths", _split(a.paths)), ("topics", [t.lower() for t in _split(a.topics)]), ("commands", _split(a.commands))):
        for v in vals:
            if v not in sc.setdefault(key, []):
                sc[key].append(v)
    for u in a.until or []:
        if u not in [c.get("spec") for c in r.get("until", [])]:
            r.setdefault("until", []).append(conditions.parse_until(u, root, r.get("when", "")))
    fb = r.setdefault("forbid", {"commands": [], "paths": []})
    for c in a.forbid_cmd or []:
        if c not in fb["commands"]:
            fb["commands"].append(c)
    for p in _split(a.forbid_path):
        if p not in fb["paths"]:
            fb["paths"].append(p)


def cmd_update(a, root):
    with store.editing(root) as mem:
        r = store.get(mem, a.id)
        if not r:
            print("nsit update: no rule %s. See `nsit list --all`." % a.id)
            return NOT_FOUND
        changed = []
        if a.text:
            r["text"] = store._clean(a.text, root)
            r["refs"] = conditions.extract_refs(r["text"], root, (r.get("scope") or {}).get("paths", []))
            r.pop("stale", None)
            changed.append("text")
        if a.why:
            r["why"] = store._clean(a.why, root)
            changed.append("why")
        if a.who:
            r["who"] = store._clean(a.who, root)
            changed.append("who")
        if a.set_paths is not None:
            r["scope"]["paths"] = _split([a.set_paths])
            changed.append("paths")
        if a.clear_until:
            r["until"] = []
            changed.append("until cleared")
        if a.paths or a.topics or a.commands or a.until or a.forbid_cmd or a.forbid_path:
            _merge_scope(r, a, root)
            changed.append("scope/conditions/blocks")
        if a.unblock:
            r["forbid"] = {"commands": [], "paths": []}
            changed.append("blocks removed")
        for needle in a.replaces_line or []:
            hit = instructions.replace_line(root, needle)
            if hit:
                r["history"].append({"when": now_iso(), "what": "replaced the line in %s: %s" % hit})
                changed.append("removed old line from %s" % hit[0])
        if a.reactivate and r["status"] != "active":
            r["status"] = "active"
            r.pop("ended", None)
            changed.append("active again")
        if not changed:
            print("nsit update: nothing to change. Give --text, --why, --paths, --until, --forbid-cmd, ...")
            return USAGE
        r["history"].append({"when": now_iso(), "what": "updated: " + ", ".join(changed)})
        render.render_all(root, mem)
    print("Updated %s (%s)." % (r["id"], ", ".join(changed)))
    _print_rule(r, verbose=True)
    return OK


def cmd_end(a, root, status="ended"):
    with store.editing(root) as mem:
        r = store.get(mem, a.id)
        if not r:
            print("nsit %s: no rule %s." % ("end" if status == "ended" else "forget", a.id))
            return NOT_FOUND
        store.end_rule(r, a.reason or ("ended by request" if status == "ended" else "forgotten by request"), status=status)
        render.render_all(root, mem)
    print("%s %s: %s\nIt is out of the instructions; the ledger keeps it with the reason." % ("Ended" if status == "ended" else "Forgot", r["id"], r["text"]))
    return OK


def cmd_learn(a, root):
    if not a.failed or not a.worked:
        print("nsit learn: give --failed and --worked commands.")
        return USAGE
    with store.editing(root) as mem:
        r, created = store.add_lesson(mem, root, a.failed, a.worked, error=a.error or "", why=a.why or "")
        if a.why:
            r["why"] = store._clean(a.why, root)
        notes = []
        for needle in a.replaces_line or []:
            hit = instructions.replace_line(root, needle)
            if hit:
                r["history"].append({"when": now_iso(), "what": "replaced the line in %s: %s" % hit})
                notes.append("removed the old line from %s" % hit[0])
        if not a.replaces_line:
            hit = store.apply_lesson_to_written_line(r, root)
            if hit:
                notes.append("updated the outdated line in %s in place (it named `%s`)" % (hit[0], r["lesson"]["failed"]))
        render.render_all(root, mem)
    print("%s %s: %s\nWhy: %s" % ("Learned" if created else "Already known, confirmed", r["id"], r["text"], r["why"]))
    for n in notes:
        print("Also: %s" % n)
    return OK


def cmd_list(a, root):
    mem = store.load(root)
    rules = mem["rules"] if a.all else store.active(mem)
    if a.json:
        print(json.dumps(rules, indent=2))
        return OK
    if not rules:
        print("No rules kept yet." if not a.all else "Nothing in memory yet.")
        return OK
    for r in rules:
        _print_rule(r, verbose=a.verbose)
    return OK


def cmd_show(a, root):
    mem = store.load(root)
    r = store.get(mem, a.id)
    if not r:
        print("No rule %s." % a.id)
        return NOT_FOUND
    print(json.dumps(r, indent=2, ensure_ascii=False))
    return OK


def cmd_check(a, root):
    with store.editing(root) as mem:
        notices = store.run_checks(mem, root)
        render.render_all(root, mem)
    stale = instructions.stale_lines(root)
    for n in notices:
        print(n)
    for s in stale:
        print("%s:%d may be stale: it mentions `%s`, which is gone%s. Line: %s" % (
            s["file"], s["lineno"], s["missing"], (" (moved to `%s`)" % s["moved_to"]) if s["moved_to"] else "", short(s["line"], 120)))
    if not notices and not stale:
        print("All kept rules still hold; no stale instruction lines found.")
    return OK


def cmd_review(a, root):
    mem = store.load(root)
    act = store.active(mem)
    print("%d active rules (%d project-wide in CLAUDE.md)." % (len(act), len([r for r in act if store.is_global(r)])))
    for r in act:
        st = r.get("stats") or {}
        age = parse_iso(r.get("when", ""))
        if st.get("shown", 0) == 0 and st.get("blocked", 0) == 0 and not store.is_global(r) and age:
            from datetime import datetime
            days = (datetime.now(age.tzinfo) - age).days
            if days >= 14:
                print("Never used in %d days: %s %s -> consider `nsit end %s --reason \"never mattered\"`" % (days, r["id"], short(r["text"], 80), r["id"]))
        if r.get("stale"):
            print("Stale: %s mentions `%s`, which is gone." % (r["id"], r["stale"]["missing"]))
    for i, x in enumerate(act):
        for y in act[i + 1:]:
            if similarity(x["text"], y["text"]) >= 0.5:
                print("Overlap: %s and %s say much the same. Merge them with --replaces." % (x["id"], y["id"]))
    env = os.environ.get("NSIT_RETIRE_AFTER", "")
    after = int(env) if env.isdigit() and int(env) > 0 else 10
    for r, n in store.idle_rules(mem, 1):
        if n >= after:
            print("Not needed in %d sessions: %s %s -> consider `nsit end %s --reason \"never mattered\"`" % (n, r["id"], short(r["text"], 80), r["id"]))
    for t in instructions.tidy_report(root, act, limit=20):
        print("Tidy: " + t)
    blocks = instructions.derived_blocks(root)
    if blocks:
        print("Blocks taken from written instructions:")
        for b in blocks:
            print("  %s `%s`  (%s:%d)" % ("command" if b["type"] == "cmd" else "edits to", b["pattern"], b["file"], b["lineno"]))
    return OK


def cmd_render(a, root):
    mem = store.load(root)
    render.render_all(root, mem)
    print("Rendered %s, .claude/rules/nsit/ and .claude/nsit/MEMORY.md." % render.claude_md_path(root).name)
    return OK


def _add_rule_args(p, required_text=False):
    p.add_argument("--text", required=required_text, help="the rule, written as an instruction")
    p.add_argument("--why", help="the reason, in the person's words where possible")
    p.add_argument("--who", help="who said or agreed it (default: the person, from git user.name)")
    p.add_argument("--paths", action="append", help="globs it applies to, comma-separated (default: whole project)")
    p.add_argument("--topics", action="append", help="kinds of task it applies to, e.g. 'migrations,release'")
    p.add_argument("--commands", action="append", help="commands it applies to, e.g. 'docker compose'")
    p.add_argument("--until", action="append", help="end condition: " + conditions.UNTIL_HELP)
    p.add_argument("--forbid-cmd", action="append", help="block commands starting like this (or 're:<regex>')")
    p.add_argument("--forbid-path", action="append", help="block edits to files matching these globs")
    p.add_argument("--replaces-line", action="append", help="remove a written instruction line containing this text")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nsit", description="Project memory for Claude Code: keep, change and end project rules.")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("remember", aliases=["add"], help="keep a rule, decision or preference")
    _add_rule_args(p, required_text=True)
    p.add_argument("--kind", default="rule", choices=store.KINDS)
    p.add_argument("--replaces", action="append", help="IDs of kept rules this one replaces")
    p.add_argument("--keep-both", action="store_true", help="keep it even if a similar rule exists")
    p.add_argument("--quote", default=None, help="what was said (default: the person's latest message)")

    p = sub.add_parser("update", help="change a kept rule")
    p.add_argument("id")
    _add_rule_args(p)
    p.add_argument("--set-paths", help="replace the path scope (empty string: whole project)")
    p.add_argument("--clear-until", action="store_true")
    p.add_argument("--unblock", action="store_true", help="stop blocking; keep the rule as a reminder")
    p.add_argument("--reactivate", action="store_true")

    for name in ("end", "forget"):
        p = sub.add_parser(name, help="end a rule (it no longer applies)" if name == "end" else "drop a rule that was wrong")
        p.add_argument("id")
        p.add_argument("--reason", default="")

    p = sub.add_parser("learn", help="keep how the project really works after a failure")
    p.add_argument("--failed", required=True)
    p.add_argument("--worked", required=True)
    p.add_argument("--why")
    p.add_argument("--error")
    p.add_argument("--replaces-line", action="append")

    p = sub.add_parser("list", help="list kept rules")
    p.add_argument("--all", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true")
    p = sub.add_parser("show", help="everything kept about one rule")
    p.add_argument("id")
    sub.add_parser("check", help="end rules whose condition is met, follow moved files, flag stale lines")
    sub.add_parser("review", help="find unused, stale and overlapping rules")
    sub.add_parser("render", help="rewrite CLAUDE.md block, folder rules and the ledger from memory.json")

    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return USAGE
    root = project_root()
    handlers = {
        "remember": cmd_remember, "add": cmd_remember, "update": cmd_update, "learn": cmd_learn,
        "end": lambda a, r: cmd_end(a, r, "ended"), "forget": lambda a, r: cmd_end(a, r, "forgotten"),
        "list": cmd_list, "show": cmd_show, "check": cmd_check, "review": cmd_review, "render": cmd_render,
    }
    return handlers[a.cmd](a, root)


if __name__ == "__main__":
    sys.exit(main())
