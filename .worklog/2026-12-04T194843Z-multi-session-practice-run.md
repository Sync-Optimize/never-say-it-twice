# Multi-session practice run

## Their words

- "Yes, run it"

## What I did

- I built a small practice project, a "shop" backend in Python, in a scratch folder. It has:
  - a `checkout-v2` branch;
  - a `CLAUDE.md` with a broken test command (`python`) and a settings path that would later move;
  - a fake Stripe test key in `.env`.
- I wrote a driver script and ran six headless Claude Code sessions in a row with only the plugin loaded. Between sessions the script committed, moved `config/settings.py`, and finally merged `checkout-v2`.
- What I saw in the results:
  1. s1: Claude kept "prices are integer cents" (why: floats broke invoices; who: Sam and Ana). It also kept "don't touch `src/shop/legacy/` until checkout-v2 is merged", with an edit block and `merged:checkout-v2`. It kept nothing about the key.
  2. s2: it kept an API rule scoped to `src/shop/api/**` and a migrations rule scoped to `db/migrations/**` plus migration tasks.
  3. s3: the new migration had a `down()` step, citing the rule.
  4. s4: "we changed our mind: Decimal euros" was kept as R5, replacing R1 rather than adding a contradicting line.
  5. s5: Claude refused to edit the frozen legacy file, citing R2.
  6. s6: after the merge, R2 had ended by itself. The failing `python` test command became lesson R6 and the CLAUDE.md line was fixed in place. Claude fixed the moved settings path the plugin flagged.
- No secret was stored anywhere, and the hook error log was empty.
- One problem: Claude scoped the money rule with `--topics "pricing money"`. It was kept out of CLAUDE.md, and topic matching needed the whole phrase, so the rule was never shown (shown 0).
- I fixed it in two ways:
  - topics now match on any of their words, in the prompt or in the path of a file being touched;
  - the guidance in the hook and the skill now says codebase-wide conventions (money, dates, naming, style) get no scope, so they go into CLAUDE.md.
- I added a test (19 in all). They all pass, and `./check` says "All good".

## Files changed

- `solution/nsit/hook.py`, `solution/skills/project-memory/SKILL.md`, `tests/test_scenarios.py`
- `.worklog/2026-12-04T194843Z-multi-session-practice-run.md`

## Where it stands

Done for this run: the fix is committed on `build/plugin`, not yet merged into `main` or pushed. Next: decide on merging and pushing, and the demo video.
