# Voice-over cue card

Read one line after each scene, then press Enter. Goes with `NOTES=0 STEP=1 ./demo/live-demo.sh ~/shop-take1`.

## 0:00 The problem
Every Claude Code session starts from zero. You agree something in passing, and tomorrow it's gone. Or it's pasted into CLAUDE.md, where it goes stale. never-say-it-twice is a plugin that learns a project while you work.

## 0:15 Remember what was agreed, and why  +  0:45 Learn from what went wrong
Nobody told Claude to save anything. The plugin spotted two rules said in passing, and Claude kept each one with the reason, who agreed it and when. The legacy rule ends by itself when checkout-v2 is merged.

CLAUDE.md said to run python, which doesn't exist here. The failure and the fix became a lesson, and the outdated line was rewritten in place instead of being contradicted.

## 1:05 What it kept, and where
The project-wide rule is one line in CLAUDE.md, with why, who and when. The legacy rule is in .claude/rules with a paths header, so it only loads for that folder. And the Stripe key from .env is kept nowhere.

## 1:30 Stop a rule being broken (a new session)
A brand-new session, and the rule is still there: Claude refuses and says which rule, who agreed it and why. And if it tried anyway, the plugin blocks the edit, so it doesn't depend on Claude remembering.

## 1:55 Keep the instructions clean (same session)
A change of mind replaces the old rule instead of adding a second line that contradicts it. The old one moves to the ledger, marked replaced.

## 2:15 Know when a rule stops applying
Ana's branch landed, so the freeze ended by itself, and the ledger says when and why. The settings file moved, so the line pointing at its old place was flagged with its new home.

## 2:45 Extensions and close
It also tidies what people wrote by hand: duplicates, contradictions, files over 200 lines. It retires rules that never come up, and rules follow the code when it moves. Plain Python, no network calls, one install command.
