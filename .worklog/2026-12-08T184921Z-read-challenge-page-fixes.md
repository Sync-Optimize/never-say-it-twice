# Read the challenge page; rule lines now say where they apply

## Their words

- "signed in, read the page now"

## What I did

- I read the challenge page in the app's built-in browser, after they signed in, and opened the FAQ on the demo video. Things it says that the starter kit doesn't:
  - the deadline is 9 Dec, 12:00 CET (the kit says 09:00);
  - scoring ends with a longer project from start to end;
  - a model reads what the plugin kept and checks that each rule says why, where it came from, and where it applies.
- I checked our output against that last point and fixed three gaps:
  - project-wide rules and lessons in the CLAUDE.md block now end with "Applies: whole project";
  - a lesson's source now names the command that failed ("learned when `npm test` failed here");
  - a written line rewritten after a failure now carries the short reason.
- When a rule is kept with no reason, `nsit remember` now tells Claude to ask the person for it and add it with `nsit update`.
- I updated the tests (29 pass), bumped the version to 0.3.2, and `./check` passes.
- I saved the deadline and scoring details to Claude's memory for this project.

## Files changed

- `solution/nsit/render.py`, `solution/nsit/instructions.py`, `solution/nsit/store.py`, `solution/nsit/cli.py`, `solution/.claude-plugin/plugin.json`
- `tests/test_scenarios.py`
- `.worklog/` (this entry)

## Where it stands

Done and committed on `build/plugin`. Not yet merged into `main` or pushed: waiting for them.
