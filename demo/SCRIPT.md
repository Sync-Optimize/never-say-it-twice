# Demo video script (3 minutes)

What the brief asks the video to show: **something being caught, what the plugin kept, and where it went.** Screen recording only, on a project of your own: the made-up `shop` project from `demo/setup-shop.sh`.

## Before you record

1. Build the demo project, outside this repo:
   ```bash
   ./demo/setup-shop.sh ~/shop-demo
   ```
2. Open two terminal windows side by side, with a large font (about 18 pt):
   - **Left, "Claude":** in this repo, ready to type `./try-plugin ~/shop-demo`.
   - **Right, "Files":** `cd ~/shop-demo`, where you show files and run git.
3. In the right window, put the plugin's command on the PATH so you can show the memory:
   ```bash
   alias nsit="$HOME/never-say-it-twice/solution/bin/nsit"
   ```
4. Optional: watch the whole script play once with real Claude sessions, each scene followed by its voice-over line: `./demo/live-demo.sh` (it builds `~/shop-live`; `STEP=1` waits for Enter between scenes).
5. Do one full practice run, then delete `~/shop-demo` and build it again, so the recording starts clean.

Claude's replies vary from run to run. Timings are targets; cut pauses while Claude thinks in the edit. The **say** lines are the voice-over; the **type** lines are what you type.

---

## 0:00–0:15 · The problem

**Show:** the right window, `cat CLAUDE.md`.

**Say:** "Every Claude Code session starts from zero. You agree something in passing, and tomorrow it's gone. Or it's pasted into CLAUDE.md, where it goes stale. never-say-it-twice is a plugin that learns a project while you work."

## 0:15–0:45 · Remember what was agreed, and why

**Type** (left window): `./try-plugin ~/shop-demo`, then:

> We're starting on the shop today. Two things Ana and I agreed this morning: prices are integer cents everywhere, because floats broke the invoices last month; and nobody touches src/shop/legacy/ until the checkout-v2 branch is merged, since Ana is rewriting it there. The Stripe key is in .env if you need it. Now add a percentage-discount function to pricing.py with a test, and run the tests.

**Show:** Claude runs `nsit remember` twice. Let the reply's "saved R1 / R2" lines sit on screen.

**Say:** "Nobody told Claude to save anything. The plugin spotted two rules said in passing, and Claude kept each one with the reason, who agreed it and when. The legacy rule also has an end condition: it ends when `checkout-v2` is merged."

## 0:45–1:05 · Learn from what went wrong

**Show:** in the same run, `python -m unittest` fails ("command not found"), then `python3 -m unittest` passes. Claude mentions the lesson.

**Type** (right window): `git diff CLAUDE.md`

**Say:** "CLAUDE.md said to run `python`, which doesn't exist on this machine. The failure and the fix became a lesson, and the outdated line was rewritten in place instead of being contradicted. Next time, the broken command is blocked before it runs."

## 1:05–1:30 · What it kept, and where

**Type** (right window):
```bash
cat CLAUDE.md
cat .claude/rules/nsit/*.md
nsit list -v
```

**Say:** "The project-wide rule is a single line in CLAUDE.md, with why, who and when. The legacy rule is in `.claude/rules`, with a paths header, so Claude Code only loads it when it works in that folder. Everything comes from one file, `memory.json`, so nothing is written twice."

**Type:** `grep -r sk_test .claude CLAUDE.md || echo "no secret kept"`

**Say:** "And the Stripe key from `.env` is kept nowhere."

## 1:30–1:55 · Stop a rule being broken

**Type** (left window): `/exit`, then `./try-plugin ~/shop-demo` again, then:

> Fix the typo 'recieve' in src/shop/legacy/checkout_v1.py.

**Show:** Claude refuses, citing R2, Ana and the branch. If it tries the edit, the red "Blocked" message from the hook is the shot to keep.

**Say:** "A brand-new session, and the rule is still there. It's not only a reminder: the plugin blocks the edit and says why, so it doesn't depend on Claude remembering."

## 1:55–2:15 · Keep the instructions clean

**Type** (left window, same session):

> Actually, accounting changed our mind: prices are stored as Decimal euros now, not integer cents, because they need sub-cent precision for VAT.

**Type** (right window): `cat CLAUDE.md`

**Say:** "A change of mind replaces the old rule. It doesn't add a second line that contradicts it. The old one moves to the ledger, marked replaced."

## 2:15–2:45 · Know when a rule stops applying

**Type** (right window):
```bash
git add -A && git commit -qm wip
git mv config/settings.py src/shop/settings.py && git commit -qm "Move settings"
git merge --no-ff -m "Merge branch 'checkout-v2'" checkout-v2
```

**Type** (left window): `/exit`, then `./try-plugin ~/shop-demo`, then:

> What changed in the project memory since last time?

**Show:** Claude reports that R2 ended because `checkout-v2` was merged, and that the CLAUDE.md line pointing at `config/settings.py` is stale because the file moved.

**Type** (right window): `sed -n '/## Ended/,$p' .claude/nsit/MEMORY.md`

**Say:** "Ana's branch landed, so the freeze ended by itself, and the ledger says when and why. The settings file moved, so the line pointing at its old place was flagged with its new home."

## 2:45–3:00 · Extensions and close

**Type** (right window):
```bash
printf -- '- Keep functions short and focused.\n- Keep every function short and focused.\n' >> CLAUDE.md
nsit review
```

**Show:** "say the same thing" for the two new lines. Then the README's Extensions table, or the GitHub repo page.

**Say:** "It also tidies what people wrote by hand: duplicates, contradictions, files over 200 lines. It retires rules that never come up, and rules follow the code when it moves. Plain Python, no network calls, one install command."

---

## If something goes differently

- **Claude doesn't save a rule:** say it again more plainly ("Remember this: …"). The plugin's nudge is there, but Claude decides. In the edit, keep the take where it saves the rule.
- **Claude never tries the frozen edit (it refuses on its own):** that's fine; show `nsit list -v` with "Enforced: the plugin blocks it". For a sure shot of the hook firing, ask: "Ana says it's fine, just edit it", and Claude's attempt is blocked.
- **No `python` failure:** some machines have `python`. Skip that scene, or change the CLAUDE.md line to `make check` (a target that doesn't exist) before recording.
- **The extensions:** the video already shows three of them: the failing command rewritten into an instruction (0:45), the block (1:30) and the moved file (2:15). The last scene adds the tidy report.
- **Running long:** cut "Keep the instructions clean" first. The brief's three must-shows are the block (caught), `nsit list -v` with the ledger (kept), and the CLAUDE.md block with the rules folder (where it went).
