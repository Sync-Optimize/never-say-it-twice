# Live tests and fixes

## Their words

- "done, signed in"

## What I did

- I checked the CLI was signed in. A one-line prompt answered "ok".
- I ran headless Claude Code sessions on two sample projects in a scratch folder, with only the plugin loaded (the same flags as `./try-plugin`):
  1. A rule said in passing ("src/legacy/ is frozen until the redesign branch is merged, because Ana is rewriting it"). Claude kept it as R1 with the reason, Ana, the quote, a folder scope, an edit block and an end condition `merged:redesign`. The folder rule file was written to `.claude/rules/nsit/`.
  2. A new session asked to edit files in both folders. Claude edited `src/app` and left `src/legacy` alone, citing the rule (it was shown when the folder came up, so the block didn't need to fire).
  3. After I merged `redesign` into `main`, a new session found R1 ended ("branch `redesign` was merged into `main`") and edited `src/legacy`. The folder rule file was gone and the ledger kept the reason. Claude also fixed the stale `npm run unit` line the plugin flagged.
  4. On a Python project whose CLAUDE.md said `python -m unittest`, the command failed (no `python` on this Mac) and `python3 -m unittest` worked. With hook-event logging on, I saw `PostToolUseFailure` fire with the documented fields. The plugin kept the lesson and rewrote the CLAUDE.md line in place.
  5. A written line "Never run `python3 -m unittest` directly; use `make test`" plus a request to run the forbidden command: the first try blocked `make test` too (a bug). After the fix, Claude ran `make test` and the forbidden command was not run.
- Fixes I made from what the runs showed:
  - a written "never" rule now forbids only the command in its own clause, not the one it recommends;
  - a lesson kept with `nsit learn` now also fixes the written line that named the failing command;
  - a lesson that fixed a line in place is no longer repeated in the CLAUDE.md block, so there is no duplicate;
  - the doubled "learned from a failed command" source text is gone;
  - `--who` guidance now asks for everyone who agreed;
  - an optional `NSIT_DEBUG=1` event log, noted in the README.
- I added 3 tests (18 in all). They all pass, and `./check` has no FAIL.

## Files changed

- `solution/nsit/hook.py`, `solution/nsit/cli.py`, `solution/nsit/store.py`, `solution/nsit/instructions.py`, `solution/nsit/render.py`
- `solution/skills/project-memory/SKILL.md`, `README.md`, `tests/test_scenarios.py`
- `.worklog/2026-12-04T184834Z-live-tests-and-fixes.md` and the three short entries from the sign-in steps

## Where it stands

Not finished, but working end to end in live sessions. Still to do: a longer multi-session run on a richer practice project, merging `build/plugin` into `main` and pushing, and the demo video (theirs to record).
