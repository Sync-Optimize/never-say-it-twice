# Consistency run on Sonnet

## Their words

- "Yes, run on Sonnet"

## What I did

- I added a `--model` option to `tests/consistency/run.py`, and ran all 7 scenarios × 3 wordings on Sonnet. First run: 68/72 checks passed, 18/21 tries.
- I read the logs of the misses. My checker was too strict on one: Sonnet set `updated_at` from `created_at`, which is UTC, and the check only looked for "utc" after `updated_at`. I fixed the check. The other misses were real plugin bugs, and I fixed them:
  - two `nsit` calls on separate lines needed approval, because the safety check refused any newline; in a headless run the rule was then never kept. A newline now counts as a separator, and anything that isn't read-only after it is still refused;
  - a rerun after a code edit (`<edit> && make check ...`) was learned as a lesson. Reruns of the same commands, scripts (`<<`), very long chains and Python errors no longer make lessons;
  - the new tidy report called "Run `make check`, not `make test`" a contradiction. It now ignores ", not `X`" contrasts, and doesn't compare lessons with the lines they rewrote.
- I added tests for each fix (29 unit tests, all pass), then reran the whole set on Sonnet: 72/72 checks, 21/21 tries.
- I updated the README (the Opus result is from version 0.2.0; the Sonnet one is from this version), bumped the version to 0.3.1, and `./check` passes.

## Files changed

- `solution/nsit/hook.py`, `solution/nsit/instructions.py`, `solution/.claude-plugin/plugin.json`
- `tests/consistency/run.py`, `tests/test_scenarios.py`, `README.md`
- `.worklog/` (this entry)

## Where it stands

Done and committed on `build/plugin`. Not yet merged into `main` or pushed: waiting for them.
