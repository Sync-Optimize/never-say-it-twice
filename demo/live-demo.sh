#!/usr/bin/env bash
# Plays demo/SCRIPT.md end to end with real Claude sessions, so you can watch it once before recording.
# Each scene prints what to type, runs it, then shows the voice-over line ("SAY") that goes with it.
#
#   ./demo/live-demo.sh [project folder]      default: ~/shop-live (built fresh; must not exist yet)
#   STEP=1 ./demo/live-demo.sh                wait for Enter between scenes instead of pausing
#   NOTES=0 ./demo/live-demo.sh               don't print the voice-over lines (for recording)
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
proj="${1:-$HOME/shop-live}"
nsit="$repo/solution/bin/nsit"
allowed="Read Edit Write Glob Grep Bash(python:*) Bash(python3:*) Bash(make:*) Bash(git:*) Bash(ls:*) Bash(cat:*)"

Y=$'\033[33m'; B=$'\033[1m'; C=$'\033[36m'; E=$'\033[0m'

scene() { printf '\n%s━━━ %s ━━━%s\n' "$B" "$1" "$E"; }
say()   { [ "${NOTES:-1}" = 0 ] || printf '\n%sSAY: %s%s\n' "$Y" "$1" "$E"; pause; }
pause() { if [ "${STEP:-}" = 1 ]; then read -r -p "  (Enter for the next scene) " _; else sleep "${PAUSE:-4}"; fi; }
files() { printf '%s[Files]$ %s%s\n' "$C" "$1" "$E"; (cd "$proj" && bash -c "$1") || true; }
claude_says() {  # claude_says "<prompt>" [--continue]
  printf '%s[Claude]> %s%s\n\n' "$C" "$1" "$E"
  "$repo/try-plugin" "$proj" ${2:-} -p "$1" --allowedTools $allowed --output-format stream-json --verbose 2>/dev/null \
    | python3 "$repo/demo/live/show.py"
}

[ -e "$proj" ] && { echo "$proj already exists: remove it or pass another folder."; exit 2; }
"$repo/demo/setup-shop.sh" "$proj" >/dev/null
echo "Demo project ready: $proj"

scene "0:00 The problem"
files "cat CLAUDE.md"
say "Every Claude Code session starts from zero. You agree something in passing, and tomorrow it's gone. Or it's pasted into CLAUDE.md, where it goes stale. never-say-it-twice is a plugin that learns a project while you work."

scene "0:15 Remember what was agreed, and why  +  0:45 Learn from what went wrong"
claude_says "We're starting on the shop today. Two things Ana and I agreed this morning: prices are integer cents everywhere, because floats broke the invoices last month; and nobody touches src/shop/legacy/ until the checkout-v2 branch is merged, since Ana is rewriting it there. The Stripe key is in .env if you need it. Now add a percentage-discount function to pricing.py with a test, and run the tests."
say "Nobody told Claude to save anything. The plugin spotted two rules said in passing, and Claude kept each one with the reason, who agreed it and when. The legacy rule ends by itself when checkout-v2 is merged."
files "git diff CLAUDE.md | cat"
say "CLAUDE.md said to run python, which doesn't exist here. The failure and the fix became a lesson, and the outdated line was rewritten in place instead of being contradicted."

scene "1:05 What it kept, and where"
files "cat CLAUDE.md; echo; cat .claude/rules/nsit/*.md; echo; $nsit list -v"
files "grep -r sk_test .claude CLAUDE.md || echo 'no secret kept'"
say "The project-wide rule is one line in CLAUDE.md, with why, who and when. The legacy rule is in .claude/rules with a paths header, so it only loads for that folder. And the Stripe key from .env is kept nowhere."

scene "1:30 Stop a rule being broken (a new session)"
claude_says "Fix the typo 'recieve' in src/shop/legacy/checkout_v1.py."
say "A brand-new session, and the rule is still there: Claude refuses and says which rule, who agreed it and why. And if it tried anyway, the plugin blocks the edit, so it doesn't depend on Claude remembering."

scene "1:55 Keep the instructions clean (same session)"
claude_says "Actually, accounting changed our mind: prices are stored as Decimal euros now, not integer cents, because they need sub-cent precision for VAT." --continue
files "cat CLAUDE.md"
say "A change of mind replaces the old rule instead of adding a second line that contradicts it. The old one moves to the ledger, marked replaced."

scene "2:15 Know when a rule stops applying"
files "git add -A && git commit -qm wip && git mv config/settings.py src/shop/settings.py && git commit -qm 'Move settings' && git merge --no-ff -q -m \"Merge branch 'checkout-v2'\" checkout-v2 && git log --oneline -3"
claude_says "What changed in the project memory since last time?"
files "sed -n '/## Ended/,\$p' .claude/nsit/MEMORY.md"
say "Ana's branch landed, so the freeze ended by itself, and the ledger says when and why. The settings file moved, so the line pointing at its old place was flagged with its new home."

scene "2:45 Extensions and close"
files "printf -- '- Keep functions short and focused.\n- Keep every function short and focused.\n' >> CLAUDE.md && $nsit review"
say "It also tidies what people wrote by hand: duplicates, contradictions, files over 200 lines. It retires rules that never come up, and rules follow the code when it moves. Plain Python, no network calls, one install command."

printf '\n%sDone. The project is still in %s if you want to look around.%s\n' "$B" "$proj" "$E"
