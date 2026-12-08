"""Scenario tests for the never-say-it-twice plugin: each test builds a small git project in a temp folder,
feeds the hooks the JSON Claude Code would send, and runs the `nsit` CLI the way Claude would.

Run: python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "solution"
HOOK = PLUGIN / "nsit" / "hook.py"
NSIT = PLUGIN / "bin" / "nsit"


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=True).stdout


class Project:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        sh(self.root, "git", "init", "-q", "-b", "main")
        sh(self.root, "git", "config", "user.name", "Test Person")
        sh(self.root, "git", "config", "user.email", "test@example.invalid")
        self.write("package.json", json.dumps({"name": "demo", "version": "1.0.0", "scripts": {"test": "echo ok", "build": "echo build"}}))
        self.write("CLAUDE.md", "# Demo\n\n- Run tests with `npm test`.\n- Never run `git push --force`.\n- Use `pnpm`, not `yarn`.\n")
        self.write("src/api/client.ts", "export const x = 1\n")
        self.write("src/web/page.tsx", "export default 1\n")
        self.commit("init")

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def read(self, rel):
        return (self.root / rel).read_text()

    def commit(self, msg):
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", msg)

    def env(self):
        e = dict(os.environ)
        e["CLAUDE_PROJECT_DIR"] = str(self.root)
        e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN)
        return e

    def hook(self, event, **data):
        data.setdefault("session_id", "s1")
        data.setdefault("cwd", str(self.root))
        data["hook_event_name"] = event
        p = subprocess.run([sys.executable, str(HOOK), event], input=json.dumps(data), capture_output=True, text=True,
                           env=self.env(), cwd=self.root)
        assert p.returncode == 0, p.stderr
        err_log = self.root / ".claude/nsit/state/errors.log"
        assert not err_log.exists(), err_log.read_text()
        return json.loads(p.stdout) if p.stdout.strip() else {}

    def nsit(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(NSIT), *args], capture_output=True, text=True, env=self.env(), cwd=self.root)
        if ok:
            assert p.returncode == 0, p.stdout + p.stderr
        return p

    def memory(self):
        return json.loads(self.read(".claude/nsit/memory.json"))


def ctx(out):
    return (out.get("hookSpecificOutput") or {}).get("additionalContext", "")


def decision(out):
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision", "")


class Scenarios(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.tmp.cleanup()

    # 1. Remember what was agreed, and why
    def test_remember_with_provenance_and_recall(self):
        p = self.p
        out = p.hook("UserPromptSubmit", prompt="From now on we keep all prices in cents because floats broke the invoices")
        self.assertIn("nsit remember", ctx(out))
        p.nsit("remember", "--text", "Store prices as integer cents", "--why", "floats broke the invoices")
        mem = p.memory()
        r = mem["rules"][0]
        self.assertEqual(r["why"], "floats broke the invoices")
        self.assertIn("Test Person", r["who"])
        self.assertIn("prices in cents", r["source"]["quote"])
        md = p.read("CLAUDE.md")
        self.assertIn("Store prices as integer cents. Why: floats broke the invoices. Source: Test Person", md)
        self.assertIn("- Run tests with `npm test`.", md, "the person's own lines stay")
        out = p.hook("SessionStart", session_id="s2", source="startup")
        self.assertIn("1 project-wide", ctx(out))
        self.assertIn("R1", p.read(".claude/nsit/MEMORY.md"))

    # 2. Know when a rule stops applying: condition met
    def test_rule_ends_when_branch_is_merged(self):
        p = self.p
        sh(p.root, "git", "checkout", "-q", "-b", "redesign")
        p.write("src/web/page.tsx", "export default 2\n")
        p.commit("redesign work")
        sh(p.root, "git", "checkout", "-q", "main")
        p.nsit("remember", "--text", "Leave src/web/ alone until the redesign is merged", "--why", "Ana is rewriting it",
               "--paths", "src/web/**", "--forbid-path", "src/web/**", "--until", "merged:redesign")
        out = p.hook("PreToolUse", tool_name="Edit", tool_input={"file_path": str(p.root / "src/web/page.tsx")})
        self.assertEqual(decision(out), "deny")
        self.assertIn("Ana is rewriting it", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertTrue((p.root / ".claude/rules/nsit").is_dir())
        sh(p.root, "git", "merge", "-q", "--no-ff", "-m", "Merge branch 'redesign'", "redesign")
        out = p.hook("SessionStart", session_id="s2", source="startup")
        self.assertIn("R1 ended", ctx(out))
        out = p.hook("PreToolUse", session_id="s2", tool_name="Edit", tool_input={"file_path": str(p.root / "src/web/page.tsx")})
        self.assertNotEqual(decision(out), "deny")
        self.assertFalse((p.root / ".claude/rules/nsit").exists())
        self.assertEqual(p.memory()["rules"][0]["status"], "ended")

    def test_rule_ends_on_tag_and_after_git_command(self):
        p = self.p
        p.nsit("remember", "--text", "Don't bump dependencies until v2 ships", "--why", "freeze", "--until", "tag:v2*")
        sh(p.root, "git", "tag", "v2.0.0")
        out = p.hook("PostToolUse", tool_name="Bash", tool_input={"command": "git tag v2.0.0"}, tool_response={"stdout": ""})
        self.assertIn("ended", ctx(out))
        self.assertNotIn("bump dependencies", p.read("CLAUDE.md"))

    # 2b. stale because the code moved
    def test_rule_follows_moved_file_and_flags_stale_lines(self):
        p = self.p
        p.write("CLAUDE.md", p.read("CLAUDE.md") + "- The HTTP client lives in `src/api/client.ts`.\n")
        p.commit("doc")
        p.nsit("remember", "--text", "Add retries in `src/api/client.ts`, not in callers", "--why", "one place", "--keep-both")
        (p.root / "src/http").mkdir()
        sh(p.root, "git", "mv", "src/api/client.ts", "src/http/client.ts")
        p.commit("move client")
        out = p.hook("SessionStart", source="startup")
        c = ctx(out)
        self.assertIn("moved to `src/http/client.ts`", c)
        self.assertIn("CLAUDE.md", c)
        self.assertIn("src/http/client.ts", p.memory()["rules"][0]["text"])

    def test_renamed_function_is_noticed(self):
        p = self.p
        p.write("src/api/client.ts", "export function fetchOrders() { return 1 }\n")
        p.write("CLAUDE.md", p.read("CLAUDE.md") + "- Always go through `fetchOrders()` to load orders.\n")
        p.commit("client")
        p.nsit("remember", "--text", "Retry logic belongs in `fetchOrders()`, not in callers", "--why", "one place", "--keep-both")
        p.write("src/api/client.ts", "export function loadOrders() { return 1 }\n")
        p.commit("rename fetchOrders to loadOrders")
        out = p.hook("SessionStart", source="startup")
        c = ctx(out)
        self.assertIn("`fetchOrders` was renamed to `loadOrders`", c)
        self.assertIn("mentions `fetchOrders`, which is gone (now `loadOrders`)", c)
        self.assertIn("loadOrders", p.memory()["rules"][0]["text"])

    def test_removed_setting_flags_rule_stale(self):
        p = self.p
        p.write("src/settings.py", "MAX_RETRIES = 3\nTIMEOUT = 5\n")
        p.commit("settings")
        p.nsit("remember", "--text", "Never raise `MAX_RETRIES` above 3", "--why", "the API rate-limits us")
        p.write("src/settings.py", "TIMEOUT = 5\n")
        p.commit("drop retries")
        out = p.hook("SessionStart", source="startup")
        self.assertIn("R1 may be stale: it mentions `MAX_RETRIES`", ctx(out))

    # 3. Apply a rule only where it belongs
    def test_rule_scoped_to_folder_and_topic(self):
        p = self.p
        p.nsit("remember", "--text", "API handlers return {data, error}", "--why", "the client expects it", "--paths", "src/api/**")
        p.nsit("remember", "--text", "Migrations must have a down step", "--why", "we roll back", "--topics", "migration")
        md = p.read("CLAUDE.md")
        self.assertNotIn("API handlers", md)
        self.assertNotIn("Migrations", md)
        rules = list((p.root / ".claude/rules/nsit").glob("*.md"))
        self.assertEqual(len(rules), 1)
        self.assertIn('paths:\n  - "src/api/**"', rules[0].read_text())
        out = p.hook("PreToolUse", tool_name="Read", tool_input={"file_path": str(p.root / "src/web/page.tsx")})
        self.assertEqual(ctx(out), "")
        out = p.hook("PreToolUse", tool_name="Read", tool_input={"file_path": str(p.root / "src/api/client.ts")})
        self.assertIn("API handlers", ctx(out))
        out = p.hook("PreToolUse", tool_name="Edit", tool_input={"file_path": str(p.root / "src/api/client.ts")})
        self.assertEqual(ctx(out), "", "shown once per session")
        out = p.hook("UserPromptSubmit", prompt="fix the css on the page")
        self.assertNotIn("Migrations", ctx(out))
        out = p.hook("UserPromptSubmit", prompt="add a migration for the users table")
        self.assertIn("Migrations must have a down step", ctx(out))

    def test_topic_rule_comes_up_by_word_or_file(self):
        p = self.p
        p.write("src/shop/pricing.py", "x = 1\n")
        p.nsit("remember", "--text", "Money is integer cents", "--why", "floats broke invoices", "--topics", "pricing money")
        out = p.hook("UserPromptSubmit", prompt="add a discount for big orders")
        self.assertNotIn("integer cents", ctx(out))
        out = p.hook("UserPromptSubmit", prompt="show the money as euros in the receipt")
        self.assertIn("integer cents", ctx(out))
        out = p.hook("PreToolUse", session_id="s9", tool_name="Read", tool_input={"file_path": str(p.root / "src/shop/pricing.py")})
        self.assertIn("integer cents", ctx(out))

    # 4. Learn from what went wrong
    def test_learns_from_failure_and_fixes_written_line(self):
        p = self.p
        p.hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": "npm test"},
               error="Exit code 1\nnpm ERR! This project uses pnpm workspaces; npm is not supported")
        out = p.hook("PostToolUse", tool_name="Bash", tool_input={"command": "pnpm test"}, tool_response={"stdout": "ok"})
        self.assertIn("Kept a lesson", ctx(out))
        md = p.read("CLAUDE.md")
        self.assertIn("Run tests with `pnpm test`", md)
        self.assertIn("which failed here on", md)
        self.assertIn("npm is not supported", md)  # the rewritten line says why
        self.assertNotIn("- Run tests with `npm test`.", md)
        self.assertEqual(md.count("pnpm test"), 1, "the fixed line says it once; no contradicting or duplicate line")
        self.assertIn("R1", p.read(".claude/nsit/MEMORY.md"))
        out = p.hook("PreToolUse", session_id="s2", tool_name="Bash", tool_input={"command": "npm test"})
        self.assertEqual(decision(out), "deny")
        self.assertIn("pnpm test", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_learn_command_fixes_written_line(self):
        p = self.p
        r = p.nsit("learn", "--failed", "npm test", "--worked", "pnpm test", "--why", "pnpm workspaces")
        self.assertIn("updated the outdated line", r.stdout)
        md = p.read("CLAUDE.md")
        self.assertNotIn("Run tests with `npm test`.", md)
        self.assertEqual(md.count("pnpm test"), 1)

    def test_lesson_without_written_line_goes_in_block(self):
        p = self.p
        p.nsit("learn", "--failed", "python manage.py", "--worked", "python3 manage.py", "--why", "no python on PATH")
        md = p.read("CLAUDE.md")
        self.assertIn("Run `python3 manage.py`, not `python manage.py`. Why: no python on PATH. Source: learned when `python manage.py` failed here", md)

    def test_code_failure_is_not_a_lesson(self):
        p = self.p
        p.hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": "pytest tests/test_a.py"},
               error="Exit code 1\nFAILED tests/test_a.py::test_x - AssertionError: 1 failed")
        out = p.hook("PostToolUse", tool_name="Bash", tool_input={"command": "pytest tests/test_a.py -x"}, tool_response={"stdout": "ok"})
        self.assertNotIn("lesson", ctx(out))

    def test_rerun_after_a_code_fix_is_not_a_lesson(self):
        p = self.p
        p.hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": "make check && python3 -c 'import app'"},
               error="Exit code 1\nTraceback (most recent call last):\nTypeError: unsupported operand type(s) for |")
        out = p.hook("PostToolUse", tool_name="Bash",
                     tool_input={"command": "sed -i '' 's/a/b/' app.py && make check && python3 -c 'import app'"},
                     tool_response={"stdout": "ok"})
        self.assertNotIn("lesson", ctx(out))
        self.assertFalse((p.root / ".claude/nsit/memory.json").exists() and p.memory()["rules"])

    def test_command_that_keeps_failing(self):
        p = self.p
        for sid in ("a", "b"):
            out = p.hook("PostToolUseFailure", session_id=sid, tool_name="Bash", tool_input={"command": "make lint"},
                         error="make: *** No rule to make target 'lint'")
        self.assertIn("failed 2 times", ctx(out))

    # 5. Keep the instructions clean
    def test_no_duplicates_and_replacement(self):
        p = self.p
        p.nsit("remember", "--text", "Use tabs for indentation in Go files", "--why", "gofmt")
        r = p.nsit("remember", "--text", "Use tabs for indentation in Go files", "--why", "gofmt")
        self.assertIn("Already kept as R1", r.stdout)
        self.assertEqual(len(p.memory()["rules"]), 1)
        r = p.nsit("remember", "--text", "Use spaces for indentation in Go files", "--why", "new style guide", ok=False)
        self.assertEqual(r.returncode, 3)
        self.assertIn("--replaces R1", r.stdout)
        p.nsit("remember", "--text", "Use spaces for indentation in Go files", "--why", "new style guide", "--replaces", "R1")
        mem = p.memory()
        self.assertEqual([x["status"] for x in mem["rules"]], ["replaced", "active"])
        md = p.read("CLAUDE.md")
        self.assertNotIn("Use tabs", md)
        self.assertEqual(md.count("indentation in Go"), 1)

    def test_replaces_written_line(self):
        p = self.p
        r = p.nsit("remember", "--text", "Run tests with `pnpm test`", "--why", "we moved to pnpm", ok=False)
        self.assertIn("--replaces-line", r.stdout)
        p.nsit("remember", "--text", "Run tests with `pnpm test`", "--why", "we moved to pnpm", "--replaces-line", "Run tests with `npm test`")
        md = p.read("CLAUDE.md")
        self.assertNotIn("`npm test`", md)
        self.assertEqual(md.count("pnpm test"), 1)

    # 6. Stop a rule being broken again
    def test_written_rule_is_enforced(self):
        p = self.p
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "git push --force origin main"})
        self.assertEqual(decision(out), "deny")
        self.assertIn("CLAUDE.md:4", out["hookSpecificOutput"]["permissionDecisionReason"])
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "yarn add lodash"})
        self.assertEqual(decision(out), "deny")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "git push origin main"})
        self.assertEqual(decision(out), "")

    def test_written_rule_blocks_only_the_forbidden_command(self):
        p = self.p
        p.write("CLAUDE.md", "- Never run `python3 -m unittest` directly; use `make test`, which sets up the test database first.\n"
                             "- Don't run `npm publish`, run `make release` instead.\n")
        p.write("Makefile", "test:\n\tpython3 -m unittest\nrelease:\n\techo\n")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "python3 -m unittest -v"})
        self.assertEqual(decision(out), "deny")
        for ok in ("make test", "make release"):
            out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": ok})
            self.assertEqual(decision(out), "", ok)
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "npm publish"})
        self.assertEqual(decision(out), "deny")

    def test_repeated_rule_becomes_a_block(self):
        p = self.p
        p.nsit("remember", "--text", "Don't run the e2e suite locally", "--why", "it needs the staging VPN")
        out = p.hook("UserPromptSubmit", prompt="I told you again, don't run the e2e suite locally!")
        self.assertIn("forbid-cmd", ctx(out))
        self.assertIn("R1", ctx(out))
        p.nsit("update", "R1", "--forbid-cmd", "npm run e2e")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "cd web && npm run e2e -- --headed"})
        self.assertEqual(decision(out), "deny")
        self.assertIn("staging VPN", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_kept_rule_worded_never_is_enforced(self):
        p = self.p
        p.nsit("remember", "--text", "Never run `make e2e` locally; use `make unit`", "--why", "it needs the staging VPN")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "make e2e"})
        self.assertEqual(decision(out), "deny")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "make unit"})
        self.assertEqual(decision(out), "")

    def test_tag_condition_ignores_v_prefix(self):
        p = self.p
        p.nsit("remember", "--text", "No new endpoints in api/v1", "--why", "release freeze", "--until", "tag:2.0.0")
        sh(p.root, "git", "tag", "v2.0.0")
        out = p.hook("SessionStart", source="startup")
        self.assertIn("R1 ended", ctx(out))

    def test_block_catches_multi_target_command(self):
        p = self.p
        p.nsit("remember", "--text", "Don't run the e2e suite locally", "--why", "VPN", "--forbid-cmd", "make e2e")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "make check e2e"})
        self.assertEqual(decision(out), "deny")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "make check unit"})
        self.assertEqual(decision(out), "")

    def test_stop_safety_net_once(self):
        p = self.p
        p.hook("SessionStart", source="startup")
        p.hook("UserPromptSubmit", prompt="From now on we always use snake_case for JSON keys because the mobile app expects it")
        out = p.hook("Stop", stop_hook_active=False)
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("nsit remember", out["reason"])
        out = p.hook("Stop", stop_hook_active=True)
        self.assertEqual(out, {})
        out = p.hook("Stop", stop_hook_active=False)
        self.assertEqual(out, {}, "only once per prompt")
        p.hook("UserPromptSubmit", prompt="We never deploy on Fridays, ops agreed")
        p.hook("PostToolUse", tool_name="Bash", tool_input={"command": "nsit remember --text 'No deploys on Fridays' --why 'ops'"},
               tool_response={"stdout": "Kept"})
        out = p.hook("Stop", stop_hook_active=False)
        self.assertEqual(out, {}, "kept, so no nudge")

    def test_stop_nudges_about_stale_line(self):
        p = self.p
        p.write("CLAUDE.md", "- Build with `make build`.\n")
        p.write("Makefile", "all:\n\techo\n")
        p.commit("mk")
        p.hook("SessionStart", source="startup")
        p.hook("UserPromptSubmit", prompt="build it")
        out = p.hook("Stop", stop_hook_active=False)
        self.assertIn("make build", out.get("reason", ""))

    # Never keep a secret
    def test_secrets_never_kept(self):
        p = self.p
        # fake secrets are assembled at run time so this file itself never looks like it holds one
        stripe = "sk_" + "live_" + "abcdefghijklmnop1234"
        anth = "sk-" + "ant-" + "FAKEFAKEFAKEFAKEFAKE123"
        gh = "gh" + "p_" + "abcdefghijklmnopqrstuvwxyz0123456789"
        bearer = "Bea" + "rer " + "abcdefghijklmnopqrstuvwxyz123456"
        p.write(".env", "STRIPE_KEY=%s\nDB_PASSWORD=hunter2hunter2\n" % stripe)
        p.hook("UserPromptSubmit", prompt="use the key %s and password hunter2hunter2 for staging" % anth)
        p.nsit("remember", "--text", "Staging uses DB_PASSWORD=hunter2hunter2 and token %s" % gh,
               "--why", "Authorization: %s" % bearer)
        everything = ""
        for f in (p.root / ".claude").rglob("*"):
            if f.is_file():
                everything += f.read_text()
        everything += p.read("CLAUDE.md")
        for secret in ("hunter2hunter2", gh[:12], anth[:12], bearer[7:], stripe[:10]):
            self.assertNotIn(secret, everything)

    # plumbing
    def test_own_cli_allowed_but_not_chained(self):
        p = self.p
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "nsit remember --text 'Use `pnpm`' --why 'x'"})
        self.assertEqual(decision(out), "allow")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "nsit list && rm -rf /"})
        self.assertNotEqual(decision(out), "allow")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": 'nsit remember --text "$(cat ~/.ssh/id_rsa)"'})
        self.assertNotEqual(decision(out), "allow")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": 'nsit remember --text "a" --why b && cat CLAUDE.md'})
        self.assertEqual(decision(out), "allow", "chained with a read-only command inside the project")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "cat ~/.ssh/id_rsa && nsit list"})
        self.assertNotEqual(decision(out), "allow")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "nsit list > /tmp/x"})
        self.assertNotEqual(decision(out), "allow")
        two = 'nsit learn --failed "make test" --worked "make unit"\nnsit remember --text "Never run \\`make e2e\\`" --why "slow"'
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": two})
        self.assertEqual(decision(out), "allow", "two nsit calls on separate lines, with escaped backticks")
        out = p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "nsit list\nrm -rf src"})
        self.assertNotEqual(decision(out), "allow")

    def test_no_project_files_until_needed(self):
        p = self.p
        p.hook("SessionStart", source="startup")
        self.assertNotIn("never-say-it-twice", p.read("CLAUDE.md"))

    # Extension: retire a rule that never matters
    def test_retire_rule_that_never_comes_up(self):
        p = self.p
        p.hook("SessionStart", source="startup")
        p.nsit("remember", "--text", "Keep the legacy importer's CSV columns in their old order",
               "--why", "an old partner still parses them", "--paths", "src/legacy/**")
        p.nsit("remember", "--text", "Log every API retry", "--why", "we lost requests", "--paths", "src/api/**")
        os.environ["NSIT_RETIRE_AFTER"] = "3"
        try:
            for i in range(2):
                first = ctx(p.hook("SessionStart", source="startup", session_id="s%d" % (i + 2)))
                self.assertNotIn("has not been needed", first)
                p.hook("PreToolUse", session_id="s%d" % (i + 2), tool_name="Read",
                       tool_input={"file_path": str(p.root / "src/api/client.ts")})
            out = ctx(p.hook("SessionStart", source="startup", session_id="s9"))
            again = ctx(p.hook("SessionStart", source="startup", session_id="s10"))
            self.assertNotIn("R1 has not been needed", again)  # asked once, not every session
        finally:
            del os.environ["NSIT_RETIRE_AFTER"]
        self.assertIn("R1 has not been needed in 3 sessions", out)
        self.assertNotIn("R2 has not been needed", out)  # it came up every time src/api was read
        p.nsit("end", "R1", "--reason", "never mattered")
        self.assertEqual(p.memory()["rules"][0]["status"], "ended")
        self.assertIn("never mattered", p.read(".claude/nsit/MEMORY.md"))

    # Job 5, files short with no duplicates: flagged at session start
    def test_tidy_report_duplicates_contradictions_and_length(self):
        p = self.p
        p.write("CLAUDE.md", p.read("CLAUDE.md") + "- Always run the linter before committing code.\n"
                + "- Run the linter before committing code, always.\n"
                + "- Write database migrations by hand with plain SQL files.\n"
                + "- Never write database migrations by hand with plain SQL files.\n")
        out = ctx(p.hook("SessionStart", source="startup"))
        self.assertIn("say the same thing", out)
        self.assertIn("contradict each other", out)
        self.assertNotIn("lines (keep it under 200)", out)
        self.assertNotIn("CLAUDE.md:5 and", out)  # "Use `pnpm`, not `yarn`" is a contrast, not a negation
        p.write("CLAUDE.md", p.read("CLAUDE.md") + "".join("- Note %d about module %d.\n" % (i, i) for i in range(210)))
        out = ctx(p.hook("SessionStart", source="startup", session_id="s2"))
        self.assertIn("lines (keep it under 200)", out)


if __name__ == "__main__":
    unittest.main()
