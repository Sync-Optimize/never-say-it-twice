# Which recording style; a cue card

## Their words

- "Looking at the time is it better that I type into the terminal and say my lines or this style you've shared? everything is on the screen including what I am meant to say"

## What I did

- I recommended the live demo runner over typing it yourself, since time is short, but without the voice-over lines on screen.
- I added `NOTES=0` to `demo/live-demo.sh`, so it doesn't print the SAY lines, and wrote `demo/CUES.md`, a cue card with every line in order to read from a phone or another window.
- One line overstated what happens in the block scene: in the live run, Claude refused on its own before the plugin's block was needed. I reworded it in the runner and the cue card. `./check` passes.

## Files changed

- `demo/live-demo.sh`, `demo/CUES.md`
- `.worklog/` (this entry)

## Where it stands

Committed on `build/plugin`, not yet merged into `main` or pushed. Waiting for them to record.
