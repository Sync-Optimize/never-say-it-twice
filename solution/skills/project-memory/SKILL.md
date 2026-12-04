---
name: project-memory
description: Keep, update and end this project's rules, decisions and lessons with the `nsit` command (the never-say-it-twice plugin). Use when the person states a rule, preference, convention, decision or correction (even in passing), agrees something with a reason, says something is temporary ("until the redesign is merged", "for this release"), repeats an instruction that was ignored, when a command fails because of how the project works, or asks what the project memory holds.
---

# Project memory with `nsit`

The plugin keeps one source of truth, `.claude/nsit/memory.json`, and renders it into:

- `CLAUDE.md`: a short managed block of project-wide rules and lessons, one line each, with why, who and when;
- `.claude/rules/nsit/*.md`: folder rules with `paths:` frontmatter, so they load only there;
- `.claude/nsit/MEMORY.md`: the full ledger, ended and replaced rules included.

Never edit those files by hand: use `nsit`, so nothing is duplicated or contradicted.

## Keep what was said

Keep a rule as soon as the person states it, without asking first, then tell them in one line what you kept.

```bash
nsit remember --text "Use pnpm, never npm" --why "the lockfile is pnpm-lock.yaml; npm rewrites it" --forbid-cmd "npm"
nsit remember --text "Don't change src/checkout/ until the redesign is merged" --why "Ana is rewriting it on the redesign branch" \
  --who "the person and Ana (design lead)" --paths "src/checkout/**" --forbid-path "src/checkout/**" --until "merged:redesign"
nsit remember --text "Migrations must be reversible: write down() too" --why "we roll back on failed deploys" --topics "migration,schema"
nsit remember --kind decision --text "Dates are stored in UTC and shown in the user's zone" --why "agreed with the API team after the DST bug"
```

- `--text`: the rule as an instruction. Keep the person's names and terms.
- `--why`: their reason. If none was given and it isn't clear from context, write "not given"; never invent one.
- `--who`: everyone who said or agreed it, when it isn't only the person you're talking to, e.g. `"Sam and Ana (design lead)"` (default: the person's git name).
- Where it applies: `--paths` (globs) for folders or files, `--topics "migration,schema"` for a kind of task, `--commands` for a command. Leave all out for conventions that hold across the codebase (money and date formats, naming, style, tooling): those go into CLAUDE.md, which is loaded every session. Don't hide a codebase-wide convention behind a topic: it would only come up when a prompt happens to use that word.
- `--until`: when it ends by itself:
  - `merged:<branch>` (or `merged:<branch>-><target>`)
  - `tag:<pattern>` such as `tag:v2.*`
  - `date:YYYY-MM-DD`
  - `exists:<path>` / `gone:<path>`
  - `contains:<file>:<text>` such as `contains:CHANGELOG.md:## 2.0.0`
  - `version:>=2.0.0`
  - `cmd:<shell command that succeeds when done>`
- `--forbid-cmd` / `--forbid-path`: when breaking the rule can be caught mechanically. A literal command prefix (`"npm"`, `"git push --force"`), or `re:<regex>`. The plugin then blocks the action instead of reminding.

## Don't duplicate, replace

If `nsit remember` answers that a similar rule exists, decide:

- `--replaces R3`: the new rule supersedes a kept one (it is marked replaced, with the reason).
- `--replaces-line "<text>"`: it supersedes a line a person wrote in CLAUDE.md or `.claude/rules/` (that line is removed).
- `--keep-both`: they are different rules.

When the person repeats something you were already told, the rule is being broken: enforce it with `nsit update R3 --forbid-cmd "..."` or `--forbid-path "..."`.

## Change and end

```bash
nsit update R3 --why "..." --paths "src/api/**" --until "tag:v2.*"
nsit end R3 --reason "the redesign shipped"       # it stopped applying
nsit forget R3 --reason "misunderstood"           # it was wrong
nsit check                                        # end met conditions now, follow moved files, list stale lines
nsit review                                       # unused, stale and overlapping rules
nsit list -v | nsit list --all | nsit show R3
```

## Learn from failures

When a command fails because of how this project works and you find the one that works:

```bash
nsit learn --failed "npm test" --worked "pnpm test" --why "this repo uses pnpm workspaces"
```

The plugin also does this by itself when a similar command works right after one failed. If a written instruction told you to run the failing command, add `--replaces-line "<that line>"` so the old line goes.

## Never keep secrets

Never put keys, tokens, passwords or `.env` values in a rule. The plugin scrubs anything that looks like one, but don't rely on that.
