# Demo video script

## Their words

- "Yes, write it"

## What I did

- I wrote `demo/setup-shop.sh`, which builds the made-up "shop" project used for the demo in any folder outside the repo. It is the same project as the multi-session practice run: a `checkout-v2` branch, a CLAUDE.md with a `python` test command and a settings path that will move, and a fake key in `.env`. It refuses to overwrite an existing folder.
- I wrote `demo/SCRIPT.md`, a 3-minute shot-by-shot script:
  - setup steps;
  - scenes with timings, prompts to type, what to show and the voice-over, covering the six jobs and secrets;
  - fallbacks for when Claude behaves differently.
  It puts the brief's three must-shows (something caught, what was kept, where it went) up front.
- I dry-ran the setup script in a scratch folder. It built the project with both branches, its tests passed, and a second run refused the existing folder. `./check` still says "All good".

## Files changed

- `demo/setup-shop.sh`, `demo/SCRIPT.md`
- `.worklog/2026-12-04T214453Z-demo-video-script.md`

## Where it stands

Done: committed on `build/plugin`, not yet merged into `main` or pushed. The recording itself is theirs to do.
