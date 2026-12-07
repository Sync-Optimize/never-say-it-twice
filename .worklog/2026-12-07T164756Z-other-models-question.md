# Does it work with other Claude models

## Their words

- "is it necessary for other Claude models to understand it?"

## What I did

- I explained which parts of the plugin work the same on any model (the blocks, learning from failed commands, ending rules, the stale checks, secret scrubbing) and which depend on the model following the plugin's prompts (keeping a rule said in chat, fixing a stale line).
- I checked the consistency run. It has no model option, and so far it has only run on the default model, not Sonnet or Haiku. I offered to add the option and run it on Sonnet.

## Files changed

- `.worklog/` (this entry)

## Where it stands

Waiting for them to decide whether to run the check on other models. This entry is on `build/plugin` and needs a merge into `main` before the deadline.
