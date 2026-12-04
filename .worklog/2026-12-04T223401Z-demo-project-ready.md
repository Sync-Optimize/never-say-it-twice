# Demo project ready for recording

## Their words

- "set up the demo project for recording"

## What I did

- I ran `demo/setup-shop.sh` to build the demo project in their home folder ([removed]/shop-demo).
- I checked it is ready to record:
  - it has the `main` and `checkout-v2` branches and a clean working tree, with no plugin files yet;
  - its tests pass with `python3`;
  - `python` is not on the PATH, so the failure-and-lesson scene will happen;
  - there is no CLAUDE.md above the project or in `~/.claude` that could leak into `./try-plugin`.

## Files changed

- `.worklog/2026-12-04T223401Z-demo-project-ready.md` (the demo project itself is outside this repo)

## Where it stands

Done: the demo project is ready. Recording is theirs to do. This entry is on `build/plugin` and needs one more merge into `main` before the deadline.
