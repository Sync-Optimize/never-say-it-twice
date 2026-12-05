# Consistency run and stale names

## Their words

- "Yes, do both"

## What I did

- **Stale names.** Rules and written CLAUDE.md lines that name a function, class or setting (`fetchOrders()`, `MAX_RETRIES`) are now checked against the code with `git grep`. When the name is gone, the plugin looks in the diff for what it was renamed to: the rule is updated, or flagged stale with the new name.
- **Two fixes found while designing the scenarios:**
  - a `tag:2.0.0` end condition also matches `v2.0.0`;
  - a kept rule worded "never run `X`" is enforced even when saved without `--forbid-cmd`.
- **Consistency driver.** I wrote `tests/consistency/run.py`. It plays seven scenarios (the six jobs plus secrets) in three wordings each, in fresh projects, through real headless Claude Code sessions with only the plugin loaded, and checks the results automatically.
- **First run: 15/21 tries fully passed (64/72 checks).** Reading the logs showed:
  - three failures were my checker counting the text of `nsit remember` commands as if `make e2e` had run (it never ran);
  - in one try, Claude chained `nsit remember ... && cat CLAUDE.md`, which the plugin didn't auto-approve, so it was refused and Claude edited CLAUDE.md by hand without a reason;
  - in one try, Claude noticed the stale `make test` line but never fixed it;
  - `make check unit lint` showed that a block on `make e2e` could be dodged with several targets on one line.
- **Fixes:**
  - `nsit` chained with read-only commands (inside the project, with no redirection or substitution) is auto-approved;
  - a new Stop hook gives one reminder per message when a stated rule wasn't kept or a reported stale line is still there;
  - multi-target commands are caught;
  - the checker bugs are fixed.
- **Second full run: 21/21 tries fully passed (72/72 checks).** The Stop hook fired in all 21 tries. In all three learning tries, Claude fixed the stale line with `nsit learn`.
- I narrowed the "they're repeating themselves" signal after the logs showed "run the tests again" set it off.
- I updated the README. There are now 26 unit tests, all passing, and `./check` says "All good".

## Files changed

- `solution/nsit/conditions.py`, `instructions.py`, `store.py`, `hook.py`, `matching.py`, `solution/hooks/hooks.json`
- `tests/test_scenarios.py`, `tests/consistency/run.py`, `README.md`
- `.worklog/2026-12-05T002059Z-consistency-run-and-stale-names.md`

## Where it stands

Done: committed on `build/plugin`, not yet merged into `main` or pushed. The demo project should be rebuilt before recording, so the video shows this version.
