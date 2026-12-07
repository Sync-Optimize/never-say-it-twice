# Extensions and a tidy report

## Their words

- "You shouldn't be adding the slack conversation anywhere. The idea is to read and improve whatever needs done, I want to win"

## What I did

- They asked that the Slack conversation not be put anywhere. I've kept it out of the code, the README and this entry. The earlier entry for that message has only a placeholder for the paste and my notes. The log rules don't let me change an earlier entry, so I told them it's there and that they can edit it themselves before pushing, as the kit's work-log README allows.
- I reread the starter kit's brief against the repo:
  - The brief's exact install command, `/plugin install never-say-it-twice --marketplace Sync-Optimize/never-say-it-twice`, works from a clean, throwaway config. The README now shows that form first.
  - Ties are decided by extensions, so I added two:
    - **Retire rules that never matter.** The plugin counts sessions and asks once about a folder, task or command rule that hasn't come up in 10 sessions (`NSIT_RETIRE_AFTER`).
    - **A tidy report for hand-written instructions.** At session start and in `nsit review`, it flags a CLAUDE.md over 200 lines, duplicate lines, and lines that contradict each other or a kept rule. A rule kept with `--keep-both` isn't flagged.
- I added two scenario tests (28 now, all passing), a README Extensions section, and an extensions beat at the end of the demo script. I bumped the version to 0.3.0.
- I ran `./check` (all PASS) and a live headless Claude session on a fresh demo project. It removed a duplicate line the tidy report flagged, and no errors were logged.

## Files changed

- `solution/nsit/store.py`, `solution/nsit/hook.py`, `solution/nsit/instructions.py`, `solution/nsit/cli.py`, `solution/.claude-plugin/plugin.json`
- `tests/test_scenarios.py`, `README.md`, `demo/SCRIPT.md`
- `.worklog/` (this entry)

## Where it stands

Done and committed on `build/plugin`. Not yet merged into `main` or pushed: waiting for them.
