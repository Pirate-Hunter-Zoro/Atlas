#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# bootstrap.sh -- POSIX convenience for the owner's Mac (install.sh, hooks,
# optional ai-config). A friend on Windows, Linux or macOS does not need this
# bash script at all: use the cross-platform standard-library Python setup:
#
#     git clone <your-fork-or-owner-repo-url> Atlas
#     cd Atlas && python3 board/bin/board setup
#
# For a fork, `origin` is your fork and `upstream` is the owner's repository;
# `board pull` brings main up to date from both when `upstream` exists.
#
#   bash board/bootstrap.sh [--name <tailnet-name>] [--no-clone]
#   bash board/bootstrap.sh --private-only
#
# It puts `board` on the path (through board/install.sh, which is the Mac
# LaunchAgent installer), sets the commit hooks, and clones ai-config only
# when you explicitly opt in with ATLAS_AI_CONFIG_URL or config.json's
# `ai_config_url`. ai-config is optional everywhere; its absence is never a
# warning or a setup problem. An ai-config directory already on disk with
# files and no .git is ADOPTED in place when a URL is configured: history is
# fetched underneath the files, nothing on disk is overwritten. It gets the
# commit-msg hook: its own .githooks/ if it carries one, Atlas's by absolute
# path if not.
#
# Atlas itself gets core.hooksPath set to its .githooks/ by ABSOLUTE path, so
# every worktree runs the same commit-msg and pre-commit hooks.
#
# `--no-clone` skips cloning ai-config; hooks are still set on Atlas and on
# ai-config if it is already there.
# `--private-only` runs the hook and ai-config steps and nothing else.
# ---------------------------------------------------------------------------
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# The repository root, one level above the tool.
ROOT="$(git -C "$HERE" rev-parse --show-toplevel 2>/dev/null || dirname "$HERE")"
# A relative, traversal or control-bearing HOME/XDG_CONFIG_HOME must not become
# a read or write path: fall back to the account's home, or ~/.config.
safe_abs() {
  local value="$1"
  [ -n "$value" ] || return 1
  case "$value" in /*) ;; *) return 1 ;; esac
  [[ "$value" =~ [[:cntrl:]] ]] && return 1
  case "/$value" in */../*|*/..) return 1 ;; esac
  printf '%s' "$value"
}
account_home() {
  local user home
  user="$(id -un 2>/dev/null)" || return 1
  if command -v getent >/dev/null 2>&1; then
    home="$(getent passwd "$user" 2>/dev/null | cut -d: -f6)"
  elif command -v dscl >/dev/null 2>&1; then
    home="$(dscl . -read "/Users/$user" NFSHomeDirectory 2>/dev/null | awk '{print $2}')"
  fi
  safe_abs "$home"
}
SAFE_HOME="$(safe_abs "${HOME:-}")" || SAFE_HOME="$(account_home)" || SAFE_HOME="/"
HOME="$SAFE_HOME"; export HOME
SAFE_CONFIG="$(safe_abs "${XDG_CONFIG_HOME:-}")" || SAFE_CONFIG="$HOME/.config"
NAME=""
CLONE=1
PRIVATE_ONLY=0

while [ $# -gt 0 ]; do
  case "$1" in
    --name)    shift; NAME="$1" ;;
    --no-clone) CLONE=0 ;;
    --private-only) PRIVATE_ONLY=1 ;;
    -h|--help) sed -n '2,40p' "$0"; exit 0 ;;
    *) echo "unknown option: $1"; exit 1 ;;
  esac
  shift
done

if [ -n "$NAME" ]; then
  case "$NAME" in
    *[[:space:]]*|*[[:cntrl:]]*|*/*|*\\*)
      echo "bootstrap.sh: --name must be one tailnet hostname with no spaces, slashes or control characters" >&2
      exit 2 ;;
  esac
fi

say()  { printf '%s\n' "$*"; }
good() { printf '  ok    %s\n' "$*"; }
warn() { printf '  ----  %s\n' "$*"; }

# --- ai-config ---------------------------------------------------------------
# Optional: a friend may keep their own checkout at ai-config/ or none at all.
# Clone only an explicitly supplied URL (ATLAS_AI_CONFIG_URL); no owner URL is
# built in, and nothing is cloned unless it is set.
AI_CONFIG="ai-config"
AI_CONFIG_URL="${ATLAS_AI_CONFIG_URL:-}"
if [ -z "$AI_CONFIG_URL" ]; then
  cfg="$SAFE_CONFIG/tutor-board/config.json"
  if [ -f "$cfg" ] && command -v python3 >/dev/null 2>&1; then
    AI_CONFIG_URL="$(python3 -c 'import json, sys
try:
    v = json.load(open(sys.argv[1], encoding="utf-8")).get("ai_config_url")
except Exception:
    v = ""
print(v if isinstance(v, str) else "")' "$cfg" 2>/dev/null || true)"
  fi
fi
case "$AI_CONFIG_URL" in
  "") ;;
  -*) echo "bootstrap.sh: ATLAS_AI_CONFIG_URL must not start with '-'" >&2; exit 2 ;;
  *[[:space:]]*|*[[:cntrl:]]*)
    echo "bootstrap.sh: ATLAS_AI_CONFIG_URL must not contain spaces or control characters" >&2; exit 2 ;;
  *://-*|*://*@-*|*@-*:*)
    echo "bootstrap.sh: ATLAS_AI_CONFIG_URL must not have a host starting with '-'" >&2; exit 2 ;;
  *::*)
    echo "bootstrap.sh: ATLAS_AI_CONFIG_URL must not use a git '::' transport" >&2; exit 2 ;;
  *@*:-*)
    echo "bootstrap.sh: ATLAS_AI_CONFIG_URL must not have a path starting with '-'" >&2; exit 2 ;;
  https://*|ssh://*|file://*|git://*) ;;
  *://*)
    echo "bootstrap.sh: ATLAS_AI_CONFIG_URL must use https, ssh, file or git" >&2
    exit 2 ;;
  *@*:?*) ;;
  /*|./*|../*|~/*|[A-Za-z]:*) ;;
  *) echo "bootstrap.sh: ATLAS_AI_CONFIG_URL is not a supported URL or path" >&2; exit 2 ;;
esac

# Fetch ai-config's history underneath files already on disk.
# Every step is non-destructive and safe to repeat: a mixed reset moves the
# index and HEAD and never the working tree, so a local edit shows as a
# modification, and only files MISSING from disk are checked out. No git
# command here may prompt: the periodic pull runs this with nobody at the terminal,
# and a username prompt there is a job that hangs until its allocation ends.
adopt() {
  local dest="$1" url="$2"
  git -C "$dest" init -q -b main >/dev/null 2>&1 || git -C "$dest" init -q || return 1
  git -C "$dest" remote add origin "$url" 2>/dev/null \
    || git -C "$dest" remote set-url origin "$url" || return 1
  GIT_TERMINAL_PROMPT=0 git -C "$dest" fetch -q origin || return 1
  git -C "$dest" reset -q origin/main || return 1
  git -C "$dest" branch -q --set-upstream-to origin/main >/dev/null 2>&1
  if [ -n "$(git -C "$dest" ls-files -d)" ]; then
    git -C "$dest" ls-files -d -z | xargs -0 git -C "$dest" checkout -- || return 1
  fi
}

ai_config() {
  local path="$AI_CONFIG" url="$AI_CONFIG_URL" dest gh_name hooks n
  dest="$ROOT/$path"
  say "Optional ai-config"
  if [ -e "$dest/.git" ] && git -C "$dest" rev-parse -q --verify HEAD >/dev/null 2>&1; then
    good "$path: already a repository"
  elif [ -z "$url" ]; then
    good "$path: not set up (optional; set ATLAS_AI_CONFIG_URL to clone your own)"
    say; return 0
  elif [ "$CLONE" -ne 1 ]; then
    good "$path: skipped (--no-clone); optional"
    say; return 0
  elif [ ! -d "$dest" ] || [ -z "$(ls -A "$dest" 2>/dev/null)" ]; then
    if GIT_TERMINAL_PROMPT=0 git clone -q -- "$url" "$dest" >/dev/null 2>&1; then
      good "$path: cloned"
    elif command -v gh >/dev/null 2>&1 \
         && [ "${url#https://github.com/}" != "$url" ] \
         && gh_name="${url#https://github.com/}" \
         && gh_name="${gh_name%.git}" \
         && [ "${gh_name#-}" = "$gh_name" ] \
         && gh repo clone "$gh_name" "$dest" -- -q >/dev/null 2>&1; then
      good "$path: cloned"
    else
      warn "$path: could not clone the configured URL (private: it needs credentials)"
      say; return 0
    fi
  elif ! adopt "$dest" "$url" >/dev/null 2>&1; then
    warn "$path: has files but no history, and adopting it from the configured URL stopped"
    say  "        no file on disk was overwritten; re-run once credentials work"
    say; return 0
  else
    n="$(git -C "$dest" status --porcelain | grep -c . || true)"
    good "$path: adopted in place; ${n:-0} local change(s) kept, uncommitted"
  fi
  # The commit-msg hook, on from the first commit -- including the ones that
  # never go through save-and-push.sh. Relative only where the repository
  # carries its own copy; a relative path anywhere else finds nothing.
  if [ -d "$dest/.githooks" ]; then hooks=".githooks"; else hooks="$ROOT/.githooks"; fi
  git -C "$dest" config core.hooksPath "$hooks"
  git -C "$dest" config core.fileMode false
  say
}

# Atlas's own hooks: commit-msg strips attribution, pre-commit is the
# commit-time gate (board/tutorboard/audit.py). Absolute, so a worktree finds
# them too.
atlas_hooks() {
  if [ -d "$ROOT/.githooks" ]; then
    chmod +x "$ROOT"/.githooks/* 2>/dev/null || true
    git -C "$ROOT" config core.hooksPath "$ROOT/.githooks"
    good "Atlas hooks: core.hooksPath = $ROOT/.githooks"
  else
    warn "no .githooks at $ROOT; commits here run no hooks"
  fi
}

if [ "$PRIVATE_ONLY" -eq 1 ]; then
  atlas_hooks
  ai_config
  exit 0
fi

say "Atlas bootstrap"
say "  repository: $ROOT"
say "  the board:  $HERE"
say

# --- the tool itself --------------------------------------------------------
bash "$HERE/install.sh" | sed 's/^/  /'
say

say "The commit hooks"
atlas_hooks
say

ai_config

# --- tailnet identity -------------------------------------------------------
if [ -n "$NAME" ]; then
  export BOARD_TAILNET_NAME="$NAME"
  # Refuse to rename a machine that already answers to something on the tailnet,
  # unless that is plainly what was meant. Renaming a live node moves the address
  # every installed app points at. `$HERE` and `$NAME` reach Python through the
  # environment, never through the source text.
  EXISTING="$(HERE="$HERE" python3 -c '
import os, sys; sys.path.insert(0, os.environ["HERE"])
from tutorboard.net import tailscale
print(tailscale.tailnet_hostname() if os.path.exists(tailscale.TS_NAME_FILE) else "")
' 2>/dev/null)"
  if [ -n "$EXISTING" ] && [ "$EXISTING" != "$NAME" ]; then
    warn "this machine already calls itself '$EXISTING' on the tailnet"
    say  "        Renaming it to '$NAME' would move the address any installed app"
    say  "        points at. If that is what you want:"
    say  "          board vpn up --hostname $NAME"
    NAME=""
  fi
fi

if [ -n "$NAME" ]; then
  HERE="$HERE" ATLAS_TAILNET_NAME="$NAME" python3 -c '
import os, sys; sys.path.insert(0, os.environ["HERE"])
from tutorboard.net import tailscale
name = os.environ["ATLAS_TAILNET_NAME"]
tailscale.set_tailnet_hostname(name)
print("  ok    this machine will call itself %r on the tailnet" % name)
'
else
  say "  ok    no --name given; this machine will call itself 'board' on a tailnet"
  say "        Two hosts cannot both be 'board'. If another machine already"
  say "        holds that name, re-run with --name <something-else>."
fi
say

# --- what is left -----------------------------------------------------------
say "Next:"
say "  tailscale serve --bg --https=443 http://127.0.0.1:8778   publish the board once (optional; owner's Mac)"
say "  board vpn             what tailscale says, and where HTTPS points"
say "  board doctor --dry    what this machine has, without spending a turn"
