#!/usr/bin/env bash
# Export the current branch for hand-off: a source archive (tracked files only) and a git bundle (full history).
#
#   scripts/export_release.sh [OUT_DIR]     # default: ../vcute-release (next to the repo, e.g. WP/vcute-release)
#
# Writes into OUT_DIR (older exports of the same branch there are replaced):
#   vcute-<branch>-<sha>.tar.gz   `git archive` of HEAD: tracked files only, so no .venv, models/, data/, state/, .env
#   vcute-<branch>.bundle         `git bundle` of the branch:  git clone -b <branch> vcute-<branch>.bundle vcute
#   RELEASE.txt                   branch, commit, how to restore, last commits
#   SHA256SUMS                    check with: sha256sum -c SHA256SUMS
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
branch=$(git rev-parse --abbrev-ref HEAD)
if [ "$branch" = "HEAD" ]; then
  echo "detached HEAD: check out a branch first" >&2
  exit 1
fi
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "tracked files have uncommitted changes: commit them first (the export contains commits only)" >&2
  exit 1
fi

out=${1:-../vcute-release}
safe=${branch//\//-}
sha=$(git rev-parse --short HEAD)
archive="vcute-$safe-$sha.tar.gz"
bundle="vcute-$safe.bundle"
mkdir -p "$out"
rm -f "$out"/vcute-"$safe"-*.tar.gz "$out/$bundle" "$out/RELEASE.txt" "$out/SHA256SUMS"

git archive --format=tar.gz --prefix=vcute/ -o "$out/$archive" HEAD
# never ship local data or secrets, even if they were committed by mistake
if tar tzf "$out/$archive" | grep -E '^vcute/(\.venv/|models/.|data/.|state/.|\.env$)'; then
  rm -f "$out/$archive"
  echo "the files above must not be in git (local data / secrets): remove them and commit" >&2
  exit 1
fi

git bundle create -q "$out/$bundle" "$branch"
if ! git bundle verify -q "$out/$bundle" >/dev/null 2>&1; then
  echo "git bundle verify failed for $out/$bundle" >&2
  exit 1
fi

{
  echo "branch:   $branch"
  echo "commit:   $(git rev-parse HEAD)"
  echo "date:     $(git log -1 --format=%cI)"
  echo "exported: $(date -Iseconds)"
  echo
  echo "Restore (check first: sha256sum -c SHA256SUMS):"
  echo "  source only, into ./vcute:  tar xzf $archive"
  echo "  with history:               git clone -b $branch $bundle vcute"
  echo "Then follow docs/DEPLOY.md (models/, data/ and .env are not included)."
  echo
  echo "Last commits:"
  git log --oneline -n 30
} > "$out/RELEASE.txt"

(cd "$out" && sha256sum "$archive" "$bundle" RELEASE.txt > SHA256SUMS)
echo "release written to $out:"
ls -l "$out"
