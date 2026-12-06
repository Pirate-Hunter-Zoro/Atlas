#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# move-residue.sh -- finish a course rename on disk.
#
#   bash board/scripts/move-residue.sh [OLD NEW]
#
# A git rename moves tracked files. It leaves ignored ones behind: a
# textbook, chapter readings, built PDFs, .ink. The old directory then has no
# `tutorboard.json`, so the board does not list it (`subjects._residue`) --
# but the renamed course is missing its textbook and readings until those
# files move. This script moves them, never overwriting a file already in the
# new directory, then removes the old directory when it is empty. Idempotent.
#
# OLD and NEW are Atlas-relative; they default to the Galois-Theory rename.
# Refused while OLD still holds tracked files: run it after that rename is
# merged, so it never moves the owner's mathematics by hand.
# ---------------------------------------------------------------------------
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(git -C "$HERE" rev-parse --show-toplevel)"
OLD="${1:-courses/Galois-Theory}"
NEW="${2:-courses/Math-Explorations}"
SRC="$ROOT/$OLD"
DST="$ROOT/$NEW"

if [[ ! -d "$SRC" ]]; then
  echo "nothing to move: $OLD is gone"
  exit 0
fi
if [[ ! -d "$DST" ]]; then
  echo "refusing: $NEW does not exist" >&2
  exit 1
fi
if git -C "$ROOT" ls-files -- "$OLD" | grep -q .; then
  echo "refusing: $OLD still has tracked files; merge the rename first" >&2
  exit 1
fi

moved=0
kept=0
while IFS= read -r -d '' item; do
  rel="${item#"$SRC"/}"
  dest="$DST/$rel"
  if [[ -d "$item" && ! -L "$item" ]]; then
    mkdir -p "$dest"
    continue
  fi
  if [[ -e "$dest" || -L "$dest" ]]; then
    echo "keep   $rel (already in $NEW)"
    kept=$((kept + 1))
    continue
  fi
  mkdir -p "$(dirname "$dest")"
  mv "$item" "$dest"
  echo "move   $rel"
  moved=$((moved + 1))
done < <(find "$SRC" -mindepth 1 -print0)

# Drop the now-empty directories, deepest first; the old root goes with them.
find "$SRC" -mindepth 1 -depth -type d -empty -delete 2>/dev/null || true
if rmdir "$SRC" 2>/dev/null; then
  echo "removed $OLD"
elif [[ -d "$SRC" ]]; then
  echo "kept $OLD: it still holds files listed above" >&2
fi
echo "moved $moved file(s), kept $kept already present"
