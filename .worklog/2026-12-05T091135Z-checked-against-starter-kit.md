# Checked against the starter kit

## Their words

- "I haven't recorded yet. Have you looked through this and followed all steps: https://github.com/proxify-hackathons/never-say-it-twice-starter"

## What I did

- I fetched the starter kit again. It hasn't changed since kick-off.
- I cloned our repo fresh from GitHub, the way judges get it, and checked each kit requirement:
  - `./check` passes everything: valid plugin, README, 21 work log entries, no secrets, nothing private;
  - the 26 unit tests pass;
  - the kit's `CLAUDE.md` work-log section, `.claude/settings.json`, `.worklog/README.md`, `try-plugin` and `check` are byte-for-byte unchanged;
  - the scripts keep their executable bits;
  - the git history is merge commits only (no squash, rebase or force-push).
- I installed the plugin from GitHub with `claude plugin marketplace add Sync-Optimize/never-say-it-twice` and `claude plugin install never-say-it-twice@never-say-it-twice`, in a throwaway config folder so their own setup was untouched. Both succeeded. The installed copy's hook blocked a forbidden command, and its `nsit` ran.
- Gaps I fixed:
  - the README now says plainly what Claude Code configuration was used to build and test it (the challenge page asks for it);
  - I bumped the plugin version to 0.2.0, so earlier installs get the update.
- `claude plugin validate` gives one warning: claude.ai (the web app) refuses plugins with a `bin/` folder. Claude Code loads it, and the challenge runs in Claude Code, so I kept it.
- Left for them: the demo video (on the shop demo project, which counts as "a project of your own") and the submission form answers.

## Files changed

- `README.md`, `solution/.claude-plugin/plugin.json`
- `.worklog/2026-12-05T091135Z-checked-against-starter-kit.md`

## Where it stands

Done on `build/plugin`, not yet merged into `main` or pushed. The video and the submission are theirs.
