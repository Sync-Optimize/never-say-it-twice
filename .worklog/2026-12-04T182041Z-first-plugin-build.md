# First plugin build

## Their words

- "Yes, start building"

## What I did

- Two helper agents read the Claude Code docs for me. One covered hooks and plugins. It reported that `PostToolUseFailure` exists, that `PreToolUse` can deny an action or add context, and that a plugin's `bin/` folder is on the Bash PATH. The other covered memory. It reported that `.claude/rules/*.md` take a `paths:` frontmatter and load only when matching files are touched.
- I designed the plugin around one source of truth, `.claude/nsit/memory.json`. It is rendered into a managed block in `CLAUDE.md`, folder rules in `.claude/rules/nsit/`, and a readable ledger.
- I wrote the plugin in plain Python 3.9 with no network or model calls:
  - hooks for SessionStart, UserPromptSubmit, PreToolUse, PostToolUse and PostToolUseFailure;
  - an `nsit` command for remember, learn, update, end, forget, list, show, check, review and render;
  - a project-memory skill;
  - end conditions (merged branch, tag, date, path, file text, version, command);
  - following moved files through git renames, and flagging stale lines in CLAUDE.md;
  - blocks from kept rules and from written "never run `X`" lines;
  - learning from a failed command followed by a working one;
  - near-duplicate and contradiction checks;
  - secret scrubbing.
- I wrote 15 scenario tests in `tests/` covering the six jobs and secrets. All pass. `claude plugin validate` passes, and so does `./check` (one WARN about the uncommitted work log, fixed by this commit).
- I tried a live headless run of Claude Code on a sample project. It stopped with "Not logged in", because the Claude Code CLI bundled with the desktop app isn't signed in. The plugin's SessionStart hook still ran in that attempt. I also ran the SessionStart hook by hand on the sample project, and it flagged the stale `npm run unit` line.
- I replaced the README with the plugin's own: what it does, how to install it, where it writes, and that it makes no network calls. I set the owner in the marketplace file.

## Files changed

- `README.md`, `.gitignore`, `.claude-plugin/marketplace.json`
- `solution/.claude-plugin/plugin.json`, `solution/hooks/hooks.json`, `solution/bin/nsit`, `solution/skills/project-memory/SKILL.md`
- `solution/nsit/__init__.py`, `util.py`, `matching.py`, `conditions.py`, `store.py`, `instructions.py`, `render.py`, `cli.py`, `hook.py`
- `tests/test_scenarios.py`
- `.worklog/2026-12-04T182041Z-first-plugin-build.md`

## Where it stands

Not finished. The first full version is built and tested with scripted hook input, but it hasn't been tried in a live Claude Code session. That needs the person to sign in to a Claude Code CLI. Next come live runs with `./try-plugin`, tuning from what they show, merging `build/plugin` into `main`, and the demo video.
