# Demo rebuilt, and chances of winning

## Their words

- [they ran `rm -rf ~/shop-demo && ~/never-say-it-twice/demo/setup-shop.sh ~/shop-demo` in the terminal; it printed getcwd errors and then "Demo project ready"]
- "Is this good enough to win the prize"

## What I did

- I checked the rebuilt demo project: both branches, a clean tree, no plugin files. The getcwd errors only meant the terminal tab had been inside the folder that was deleted, so that tab needs `cd ~/shop-demo` again.
- I gave an honest assessment against the scoring:
  - I can't know whether it wins, since other entries and the hidden scenarios are unseen.
  - Strengths: all six jobs are covered and shown working live, the kept entries carry why, source and scope, it has no secrets and no network calls, and the tests pass.
  - Risks: capture depends on Claude following the plugin's nudges; scoring is three tries on scenarios I haven't seen; staleness covers files and scripts but not renamed functions; it is untested on Linux; and it has few extensions.
- I suggested what would most improve the odds before the deadline.

## Files changed

- `.worklog/2026-12-04T223634Z-rebuild-and-chances.md`

## Where it stands

Waiting for them to choose whether to harden the plugin further before recording. This entry is on `build/plugin` and needs a merge into `main` before the deadline.
