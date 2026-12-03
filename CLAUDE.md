# corso-notebooklm-skill

@README.md

The README above is the documentation for people: what the skill does, its files, its checks and how to contribute. What follows is only what a Claude Code session working on this repository needs on top of it.

## The skill

- `skills/corso-notebooklm/SKILL.md` is the procedure Claude follows when the skill runs, and the scripts are its tools: a change to how the skill works goes there, not here or in the README.
- `SKILL.md`, its references and the README are in Italian, for the user; code, comments, commit messages and pull requests are in English.
- The skill installed on this machine is a symlink to `skills/corso-notebooklm` in the main clone, `~/corso-notebooklm-skill`: whatever is checked out there is what runs, in any project. A session in a worktree edits its branch, but `/corso-notebooklm` still runs the main clone's version.

## Checks

- `sh .githooks/pre-push` runs every check of the CI in about a second: run it before saying that a change works.
- A Python script with logic of its own keeps an `assert`-based `demo()` that fails if the logic breaks. The list of modules whose `demo()` runs is written by hand in `.githooks/pre-push`: add a new script to it.

## Git

- Work on a branch, never on `main`; for a task of its own, `scripts/new-worktree.sh <branch>`.
- Merge a pull request only when asked, and only with `scripts/ff-merge.sh <N>` from the branch's checkout (README, Contribuire).

## Public repository

The repository is public: never commit a `MoodleSession` cookie, course material, recordings, transcripts, or a Virtuale page that `tests/test_virtuale.py --riduci` has not reduced.
