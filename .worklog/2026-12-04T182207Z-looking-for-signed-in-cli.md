# Looking for the signed-in CLI

## Their words

- "I'm signed in"

## What I did

- I looked for a Claude Code CLI to run live tests with:
  - `~/.local/bin`, Homebrew and npm/bun global folders;
  - the login shell PATH, and a search of the home folder;
  - the Terminal panel, which has no tabs open.
- I found no `claude` command installed.
- The only CLI on the machine is the one bundled with the desktop app. A test prompt to it still answered "Not logged in".
- I did not use the desktop app's own sign-in for child processes.

## Files changed

- `.worklog/2026-12-04T182207Z-looking-for-signed-in-cli.md`

## Where it stands

Waiting for them: I need to know where they signed in (which `claude` command), or for them to install the CLI and sign in from a terminal, before the live tests can run.
