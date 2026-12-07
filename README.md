# never-say-it-twice

A Claude Code plugin that gives Claude a project memory. It keeps what you agree in passing, with who said it, when and why. It ends a rule when its condition is met or when the code it points to has moved. It brings a rule up only in the folder, task or command it belongs to. It learns from commands that fail, and it blocks a rule that keeps getting broken instead of repeating it.

Built for Proxify's *Never say it twice* challenge.

## Install

```bash
/plugin install never-say-it-twice --marketplace Sync-Optimize/never-say-it-twice
```

Or in two steps: `/plugin marketplace add Sync-Optimize/never-say-it-twice`, then `/plugin install never-say-it-twice@never-say-it-twice`.

Or try it from a checkout without installing: `claude --plugin-dir /full/path/to/never-say-it-twice/solution`.

Needs `python3` (3.9 or newer, standard library only) and `git`. Both come with macOS (Xcode command line tools) and most Linux systems.

## What it does

| Job | How |
|---|---|
| **Remember what was agreed, and why** | When you state a rule, decision or correction, the `UserPromptSubmit` hook spots it and has Claude keep it with `nsit remember`. The rule records the text, the reason, who said it (your git name, or a name Claude passes), when, the words you used, and where it applies. Project-wide rules go into a short managed block in `CLAUDE.md`, so every later session starts with them. |
| **Know when a rule stops applying** | A rule can end by itself: `--until merged:redesign`, `tag:v2.*`, `date:2026-12-20`, `gone:<path>`, `contains:CHANGELOG.md:## 2.0.0`, `version:>=2.0.0` or `cmd:<check>`. These are checked at session start, on every prompt, and right after git commands such as merge, tag or pull. When the code moves, a rule pointing at `src/api/client.ts` follows the file to its new path (found from git renames), and a rule naming `fetchOrders()` follows a rename to `loadOrders()` (found from the diff). If the file, script, function or setting is simply gone, the rule is flagged as stale. Lines people wrote in `CLAUDE.md` that point to vanished files, scripts, functions or settings are flagged too, and Claude is asked to fix them. |
| **Apply a rule only where it belongs** | Folder rules are written to `.claude/rules/nsit/*.md` with `paths:` frontmatter, so Claude Code loads them only for matching files. The `PreToolUse` hook also brings them up the first time Claude reads, edits or runs a command on a matching path. Task rules (`--topics migration`) and command rules (`--commands "docker compose"`) are not written into any always-loaded file. They come up only when a prompt or command matches. |
| **Learn from what went wrong** | When a Bash command fails (`PostToolUseFailure`) and a similar one then works, for example `npm test` then `pnpm test`, the plugin keeps a lesson with the error as the reason. A command that is environmental rather than a test failure is the one it learns from. If a written instruction told Claude to run the failing command, that line is rewritten in place. Next session, the failing command is blocked with the one that works. A command that keeps failing across sessions is raised so Claude records how the project really does it. |
| **Keep the instructions clean** | One source of truth (`memory.json`) is rendered into the files Claude reads, so nothing is written twice. `nsit remember` refuses a near-duplicate or a contradiction until Claude chooses `--replaces R3` (the old rule is marked replaced), `--replaces-line "..."` (a line someone wrote is removed), or `--keep-both`. Ended rules leave the instructions but stay in the ledger. At session start it also checks the lines people wrote: a `CLAUDE.md` over 200 lines, two lines that say the same thing, or a line that contradicts another or a kept rule. Claude is asked to fix each one. `nsit review` lists all of this on demand. |
| **Stop a rule being broken again** | Rules with `--forbid-cmd` / `--forbid-path` are enforced by `PreToolUse`, which denies the action and gives the rule, the reason and who agreed it. A kept rule worded "never run `X`" is enforced even without the flag. A block on `make e2e` also catches `make check e2e`, and `git push --force` also catches `git push origin main --force`. Written instructions are enforced too: `Never run \`git push --force\``, `Don't edit \`db/schema.sql\``, `Use \`pnpm\`, not \`yarn\``. When you repeat yourself ("I told you again…"), Claude is told to turn the rule into a block rather than remember it again. |

**A safety net at the end of each turn.** A `Stop` hook checks two things, once per message. Did you state a rule that nothing kept? Is a stale line it reported still unfixed? If so, Claude gets one reminder to finish the job (or to say why not) before it stops.

**Never keeps a secret.** Everything the plugin stores is scrubbed first. That covers API keys and tokens, `key=value` secrets, credentials in URLs, bearer tokens, private keys, long random strings, and any value found in the project's `.env*` files.

## Extensions

Beyond the six jobs (the brief's tie-breaker):

| Extension | What it does |
|---|---|
| **A failing command becomes an instruction** | A command that failed and then worked in another form becomes a lesson. If a written line told Claude to run the failing form, that line is rewritten in place. The failing form is blocked next time, and a command that keeps failing across sessions is raised so Claude records how the project really does it. |
| **Retire rules that never matter** | The plugin counts sessions and notes each time a folder, task or command rule comes up. A rule that hasn't come up in 10 sessions (`NSIT_RETIRE_AFTER` changes this) is put to the person once. Retiring it takes it out of the instructions and keeps it in the ledger. |
| **Back a rule with a check** | A rule that can be checked mechanically (`--forbid-cmd`, `--forbid-path`, or worded "never run `X`" / "don't edit `Y`") is enforced by the `PreToolUse` hook, so it doesn't depend on Claude remembering it. |
| **Rules follow the code** | A rule pointing at a file follows it when git shows the file moved. A rule naming a function follows a rename found in the diff. |
| **Tidy report** | Finds long instruction files, duplicate lines and contradictions in what people wrote by hand, not only in what the plugin keeps. |
| **End-of-turn safety net** | The `Stop` hook catches a stated rule that nothing kept, and a stale line that wasn't fixed. |
| **Consistency run** | `tests/consistency/run.py` replays every job with real Claude sessions, in three wordings each, and checks the outcome. |

## What it writes, and where

All inside the project you use it in. Nothing goes in your home folder.

| Path | What | Loaded by Claude? |
|---|---|---|
| `.claude/nsit/memory.json` | The source of truth: every rule, decision and lesson, with why, who, when, source, scope, end conditions, blocks, usage counts and history. | No |
| `.claude/nsit/MEMORY.md` | The same as a readable ledger, ended and replaced rules included. | No |
| `CLAUDE.md` (a block between `<!-- never-say-it-twice:begin … -->` and `<!-- never-say-it-twice:end -->`) | Project-wide rules and lessons, one line each. The rest of the file is left alone, except a line you or Claude chose to replace. | Yes, every session |
| `.claude/rules/nsit/*.md` | Folder rules, with `paths:` frontmatter. | Only for matching files |
| `.claude/nsit/state/` | Per-session scratch: your last message (scrubbed, so a rule can quote it), which rules were shown, recent failures, an error log. Git-ignored by its own `.gitignore`. | No |

Commit `memory.json`, `MEMORY.md`, `CLAUDE.md` and `.claude/rules/nsit/` so the memory travels with the repo.

## Network and model calls

None. The plugin is plain Python run by hooks. It makes no network calls and no model calls of its own. Judgement, such as deciding whether a message holds a rule and what its reason and scope are, comes from the Claude session you are already in. The hooks tell that session when to keep something, and it runs `nsit`.

## How it works

```
solution/
  .claude-plugin/plugin.json
  hooks/hooks.json            SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, PostToolUseFailure, Stop
  bin/nsit                    the command Claude runs (on the Bash PATH while the plugin is on)
  skills/project-memory/      when and how to use nsit
  nsit/
    hook.py                   the hooks
    cli.py                    nsit remember | learn | update | end | forget | list | show | check | review | render
    store.py                  memory.json, similar-rule detection, lessons, expiry and staleness checks
    conditions.py             end conditions, references in rule text, finding where a file moved
    instructions.py           reads CLAUDE.md and .claude/rules: written blocks, stale lines, replacing a line
    render.py                 writes the CLAUDE.md block, folder rule files and the ledger
    matching.py               globs, command patterns, text similarity
    util.py                   git, locking, secret scrubbing
```

The `PreToolUse` hook lets Claude run its own `nsit` command without a permission prompt, alone or chained only with read-only commands (`cat`, `ls`, `grep`, `head`, `git status`/`diff`/`log`/`show`) that stay inside the project. It never allows command substitution or redirection. Anything else goes through the normal permission check.

## The `nsit` command

```bash
nsit remember --text "Don't change src/checkout/ until the redesign is merged" --why "Ana is rewriting it" \
  --who "Ana" --paths "src/checkout/**" --forbid-path "src/checkout/**" --until "merged:redesign"
nsit learn --failed "npm test" --worked "pnpm test" --why "pnpm workspaces"
nsit update R3 --forbid-cmd "npm run e2e"      nsit end R3 --reason "shipped"      nsit forget R3
nsit list -v      nsit show R3      nsit check      nsit review
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The scenario tests build a small git project in a temp folder. They feed the hooks the JSON Claude Code sends and run `nsit` the way Claude does, with one or more tests for each of the six jobs, plus secrets.

`tests/consistency/run.py` plays each job (and secrets) with real headless Claude Code sessions, with only this plugin loaded. Each scenario runs in three different wordings, each in a fresh project, and the script checks what was kept and what Claude did. The last full runs passed 21/21 tries (72/72 checks): on Sonnet with this version, and on Opus with version 0.2.0. It uses your own Claude login and about 50 short sessions; `--model sonnet` picks the model:

```bash
python3 tests/consistency/run.py --jobs 4 --model sonnet
```

Set `NSIT_DEBUG=1` before starting Claude to log every hook event the plugin receives to `.claude/nsit/state/events.log`. Errors are always logged to `.claude/nsit/state/errors.log`; a failing hook never interrupts Claude.

## Work log and Claude Code configuration

- **Work log:** `.worklog/` has one entry per Claude reply, kept by Claude while building this, as the starter kit's `CLAUDE.md` asks.
- **Configuration used to build it:** the starter kit's `CLAUDE.md` (it keeps the work log) and `.claude/settings.json` (it lets Claude write the log without asking), both unchanged. It was built in the Claude Code desktop app with Claude Opus 5.5, with no personal `CLAUDE.md`.
- **Testing configuration:** `./try-plugin` (from the kit) runs Claude Code with only this plugin, with no personal settings, hooks, plugins, MCP servers or auto memory. `tests/consistency/run.py` uses the same flags for its headless sessions.
