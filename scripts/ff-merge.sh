#!/usr/bin/env bash
# Rebase the PR branch on its base and fast-forward the base onto it, so the commits keep their signatures.
# Usage: scripts/ff-merge.sh [pr-number]   (default: the open PR of the current branch)
set -euo pipefail
if [ $# -gt 0 ]; then
  pr=$1
else
  read -ra prs <<< "$(gh pr list --head "$(git branch --show-current)" --json number -q '.[].number' | paste -sd ' ' -)"
  case ${#prs[@]} in
    0) echo "No open PR for this branch."; exit 1 ;;
    1) pr=${prs[0]} ;;
    *) read -rp "Open PRs for this branch: ${prs[*]}. Which one? " pr ;;
  esac
fi
read -r branch base <<< "$(gh pr view "$pr" --json headRefName,baseRefName -q '"\(.headRefName) \(.baseRefName)"')"

git fetch origin
git switch "$branch"
git merge-base --is-ancestor "origin/$branch" HEAD \
  || { echo "$branch is behind origin/$branch: pull it first."; exit 1; }

# The ruleset of main refuses unsigned commits (made on GitHub or in a cloud session, say):
# if the branch has one, the rebase recreates every commit, signed with your key.
unsigned=
[[ $(git log --format=%G? "origin/$base..HEAD") == *N* ]] && unsigned=1

# The rebase re-signs every commit with your key: ask before doing it to someone else's commits.
if [ -n "$unsigned" ] || ! git merge-base --is-ancestor "origin/$base" HEAD; then
  me=$(gh api user -q .login)
  others=$(gh pr view "$pr" --json commits -q '.commits[].authors[] | if (.login // "") == "" then .email else .login end' \
    | sort -u | grep -vxF "$me" | paste -sd ' ' - || true)
  if [ -n "$others" ]; then
    read -rp "Rebasing re-signs the commits of $others with your key. Go on? [y/N] " answer
    [ "$answer" = y ] || exit 1
  fi
fi
git rebase ${unsigned:+--force-rebase} "origin/$base"
if [ "$(git rev-parse HEAD)" != "$(git rev-parse "origin/$branch")" ]; then
  git push --force-with-lease origin "$branch"
  echo "Rebased onto $base: wait for the CI, then run again."; exit 1
fi

# Exits non-zero while a check is failing or still running.
gh pr checks "$pr"

# Pushing the branch head straight to the base: the server takes only a fast-forward,
# and if it refuses, nothing has changed locally.
git push origin "$branch:$base"

# GitHub closes the PRs into a deleted branch: move them onto the base, which now holds the branch.
for n in $(gh pr list --base "$branch" --json number -q '.[].number'); do
  gh pr edit "$n" --base "$base"
  echo "Retargeted #$n from $branch to $base."
done

echo "Merged #$pr ($branch) into $base. Remove the branch and its worktree, from a checkout that is not on it, with:"
echo "  scripts/remove-worktree.sh $branch"
