#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# setup.sh -- the macOS convenience toolchain for this owner's Mac: build every
# workspace's environment (Homebrew union, mise pins, Lean/Go/Python subjects,
# subject tool descriptors).
#
#     bash scripts/setup.sh
#
# This is not the only setup and not required for a friend on Windows, Linux
# or macOS, nor for terminal use. The cross-platform standard-library Python
# path is:
#
#     python3 board/bin/board setup
#
# Off a Mac this script refuses; use `board setup` there.
#
# 1. The system tools. `brew bundle` on the union of the root
#    Brewfile and every subject's own, sorted and deduplicated into
#    ~/.local/state/atlas-setup/Brewfile.all (rewritten only when it changes,
#    board/tutorboard/toolplan.py), installing what is missing and moving
#    nothing that is there (--no-upgrade). Never --cleanup: the machine holds
#    formulae no Brewfile names, and one a deleted subject declared stays
#    installed, named by `board doctor`. Nothing needs root.
# 2. Every workspace, found the way the board finds them (`subjects.all`),
#    never from a list. ai-config is optional: its absence is reported as
#    optional and is never a problem or exit failure. A workspace is built by
#    what it holds:
#      pyproject.toml   uv sync, with the `test` extra
#      lean-toolchain   its own scripts/setup.sh when it has one. Otherwise
#                       elan, installed into ~/.elan when it is missing; the
#                       prebuilt cache, when lake-manifest.json asks for the
#                       library that ships one; then lake build
#      go.mod           go mod download
#    and by what it pins, each counted at its root and one directory down
#    (never in target/, build/, .dart_tool/, .venv/, node_modules/, zig-out/,
#    .zig-cache/ or zig-pkg/):
#      mise.toml        mise install --locked -- <its tools>, which installs
#                       only what mise.lock records (with a URL for this
#                       platform; `mise lock` writes it)
#      Cargo.toml       mise exec -- cargo fetch --locked
#      pubspec.yaml     mise exec -- flutter pub get --enforce-lockfile
#      build.zig.zon    mise exec -- zig build --fetch, only when the nearest
#                       mise.toml pins zig (else "zig skipped"); it is its
#                       own lockfile, holding each dependency's hash
#    A pin moves only by a commit of mise.toml and mise.lock. mise runs in a
#    directory only once toolplan's `mise_chain_problem` passes every config
#    it reads there: mise renders each as a template and runs its hooks, and
#    a clone brings them. A refused directory is skipped, a REFUSED line.
#    Every mise run goes through toolplan's `mise-run`, which trusts the
#    checked configs for that run only (`mise_env`). Nothing runs `mise
#    trust`: mise trusts a path, and a later pull changes what is behind it.
#    Atlas's root mise.toml is installed first, re-locked only where
#    brew-upgrade.py's `lock_stale` says, so a clean clone never is.
# 3. The subjects' tool descriptors, <subject>/tools/<name>.sh: each one this
#    Mac lacks is installed (scripts/tools.sh install).
#
# Idempotent: a second run changes nothing and says so. One line per workspace;
# what each step printed is in ~/.local/state/atlas-setup/<workspace>.log.
# ---------------------------------------------------------------------------
set -uo pipefail

[ "$(uname -s)" = Darwin ] || { echo "setup.sh: this is the macOS convenience toolchain and this is not a Mac; use: python3 board/bin/board setup" >&2; exit 1; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# A relative, traversal or control-bearing HOME/XDG_STATE_HOME must not become
# a write path: fall back to the account's home or ~/.local/state.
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
SAFE_STATE="$(safe_abs "${XDG_STATE_HOME:-}")" || SAFE_STATE=""
LOGS="${SAFE_STATE:-$HOME/.local/state}/atlas-setup"
mkdir -p "$LOGS"

# launchd and a bare ssh hand over a short PATH; the tools live in these.
for d in /opt/homebrew/bin /usr/local/bin "$HOME/.local/bin" "$HOME/.elan/bin"; do
  [ -d "$d" ] && case ":$PATH:" in *":$d:"*) ;; *) PATH="$d:$PATH" ;; esac
done
# mise's shims last, so a subject's pinned python never stands in for the
# python3 this script and the board run.
case ":$PATH:" in *":$HOME/.local/share/mise/shims:"*) ;; *) PATH="$PATH:$HOME/.local/share/mise/shims" ;; esac
export PATH

# board/tutorboard/toolplan.py, which reads the Brewfiles, markers and descriptors.
plan() { (cd "$ROOT/board" && TUTORBOARD_COURSES="$ROOT" python3 -B -m tutorboard.toolplan "$@" --atlas "$ROOT"); }

# Runs the rest of the arguments in directory $1 under toolplan's mise_env,
# after the same check mise_ok makes.
mise_in() {
  local d="$1"; shift
  (cd "$ROOT/board" && TUTORBOARD_COURSES="$ROOT" python3 -B -m tutorboard.toolplan --atlas "$ROOT" mise-run "$d" -- "$@")
}

# May mise run in directory $1? toolplan checks every config mise reads
# there. When not, the reason goes on the array `refused` (once) and in $2,
# the log, and this fails.
refused=()
mise_ok() {
  local why r
  why="$(plan mise-chain "$1" 2>>"$2")" && return 0
  [ -n "$why" ] || why="the mise config check did not answer"
  printf 'mise refused in %s: %s\n' "$1" "$why" >>"$2"
  for r in ${refused[@]+"${refused[@]}"}; do [ "$r" = "$why" ] && return 1; done
  refused+=("$why")
  return 1
}

failed=0

line() { printf '%-32s %s\n' "$1" "$2"; }

# ---- 1. system tools --------------------------------------------------------
if ! command -v brew >/dev/null 2>&1; then
  line "Brewfile" "FAILED -- brew is not on the PATH; https://brew.sh"; failed=1
elif ! union="$(plan union --write 2>"$LOGS/brew.log")"; then
  line "Brewfile" "FAILED -- the union was not written; $LOGS/brew.log"; failed=1
elif brew bundle install --no-upgrade --file="$LOGS/Brewfile.all" >"$LOGS/brew.log" 2>&1; then
  line "Brewfile" "ok (Brewfile.all $union)"
else
  line "Brewfile" "FAILED -- $LOGS/brew.log"; failed=1
fi

# ---- 1b. Atlas's own pinned tools -------------------------------------------
# Atlas's root is not a subject, so its mise.toml is read here rather than by
# the subject loop below. Both setup and the upkeep hook install it.
if [ -f "$ROOT/mise.toml" ]; then
  : >"$LOGS/atlas-root.log"
  refused=()
  if ! mise_ok "$ROOT" "$LOGS/atlas-root.log"; then
    line "atlas root" "REFUSED -- ${refused[0]}"; failed=1
  else
    root_bad=0
    root_pins=()
    while IFS= read -r t; do [ -n "$t" ] && root_pins+=("$t"); done < <(plan root-mise-tools)
    if [ "${#root_pins[@]}" -gt 0 ]; then
      # Why the lock needs `mise lock` (brew-upgrade.py's lock_stale), or nothing.
      stale="$(python3 -B "$ROOT/scripts/brew-upgrade.py" lock-stale "$ROOT" "${root_pins[@]}" 2>>"$LOGS/atlas-root.log")"
      [ -n "$stale" ] && echo "mise lock: $stale" >>"$LOGS/atlas-root.log"
      if ! {
        { [ -z "$stale" ] || mise_in "$ROOT" mise lock; } \
        && mise_in "$ROOT" mise install --locked -- "${root_pins[@]}";
      } >>"$LOGS/atlas-root.log" 2>&1; then
        root_bad=1
      fi
    fi
    if [ "$root_bad" = 0 ]; then
      line "atlas root" "ok (mise install)"
    else
      line "atlas root" "FAILED -- $LOGS/atlas-root.log"; failed=1
    fi
  fi
fi

# ---- 2. the workspaces -----------------------------------------------------
# ai-config is optional everywhere: its absence is never a setup problem and
# never an exit failure.
if [ ! -e "$ROOT/ai-config/.git" ]; then
  line "ai-config" "not present (optional)"
fi

workspaces="$(cd "$ROOT/board" && TUTORBOARD_COURSES="$ROOT" python3 -c '
from tutorboard import subjects
for w in subjects.all():
    print(w["id"])
')" || { line "workspaces" "FAILED -- board/tutorboard/subjects.py did not answer"; exit 1; }

# Does this pyproject.toml declare the optional extra named $2?
has_extra() {
  awk -v want="$2" '
    /^\[/ { inside = ($0 == "[project.optional-dependencies]") ; next }
    inside && $1 == want && $2 == "=" { found = 1 }
    END { exit !found }' "$1"
}

# elan, Lean's toolchain manager, from its official installer into ~/.elan,
# when it is missing. --no-modify-path: no shell profile is edited, and this
# run puts ~/.elan/bin on its own PATH. --default-toolchain none: each
# workspace's lean-toolchain names its own, and elan fetches it on first use.
need_elan() {
  command -v elan >/dev/null 2>&1 && return 0
  local tmp ok=1
  tmp="$(mktemp -d)" || return 1
  curl -sSfL https://elan.lean-lang.org/elan-init.sh -o "$tmp/elan-init.sh" \
    && sh "$tmp/elan-init.sh" -y --no-modify-path --default-toolchain none && ok=0
  rm -rf "$tmp"
  case ":$PATH:" in *":$HOME/.elan/bin:"*) ;; *) PATH="$HOME/.elan/bin:$PATH"; export PATH ;; esac
  [ "$ok" = 0 ] && command -v elan >/dev/null 2>&1
}

# A Lean workspace, in a subshell so its cd stays there: the prebuilt cache
# only when the manifest pins the library that ships one (`lake exe cache get`
# is that library's executable), then the build.
lean_build() (
  cd "$1" || exit 1
  if grep -q -E '"name": *"mathlib"' lake-manifest.json 2>/dev/null; then
    lake exe cache get || exit 1
  fi
  lake build
)

# Every marker, one line each: subject, marker, lockfile, directory.
markers="$(plan markers)" || { line "markers" "FAILED -- board/tutorboard/toolplan.py did not answer"; failed=1; }
TAB="$(printf '\t')"

# The directories in subject $1 that hold marker $2.
marker_dirs() {
  printf '%s\n' "$markers" | awk -F"$TAB" -v id="$1" -v m="$2" '$1 == id && $2 == m { print $4 }'
}

for id in $workspaces; do
  ws="$ROOT/$id"
  log="$LOGS/${id//\//_}.log"
  : >"$log"
  did=""
  bad=0
  refused=()

  if [ -f "$ws/pyproject.toml" ]; then
    extras=()
    has_extra "$ws/pyproject.toml" test && extras+=(--extra test)
    if (cd "$ws" && uv sync --locked ${extras[@]+"${extras[@]}"}) >>"$log" 2>&1; then
      did="uv sync${extras[*]:+ ${extras[*]}}"
    else
      did="uv sync"; bad=1
    fi
  fi

  if [ -f "$ws/lean-toolchain" ]; then
    if [ -f "$ws/scripts/setup.sh" ]; then
      bash "$ws/scripts/setup.sh" >>"$log" 2>&1 || bad=1
    else
      { need_elan && lean_build "$ws"; } >>"$log" 2>&1 || bad=1
    fi
    did="${did:+$did, }lean"
  fi

  if [ -f "$ws/go.mod" ]; then
    (cd "$ws" && go mod download) >>"$log" 2>&1 || bad=1
    did="${did:+$did, }go mod download"
  fi

  # The pinned toolchains first, then what builds with them.
  while IFS= read -r d; do
    [ -n "$d" ] || continue
    # Named: --locked fails on any tool mise.lock lacks, and the owner's
    # global config's tools are in no subject's lock.
    pins=()
    while IFS= read -r t; do [ -n "$t" ] && pins+=("$t"); done < <(plan pinned "$d")
    [ "${#pins[@]}" -gt 0 ] || continue
    mise_ok "$d" "$log" || continue
    mise_in "$d" mise install --locked -- "${pins[@]}" >>"$log" 2>&1 || bad=1
    case "$did" in *"mise install"*) ;; *) did="${did:+$did, }mise install" ;; esac
  done < <(marker_dirs "$id" mise.toml)
  while IFS= read -r d; do
    [ -n "$d" ] || continue
    mise_ok "$d" "$log" || continue
    mise_in "$d" mise exec -- cargo fetch --locked >>"$log" 2>&1 || bad=1
    case "$did" in *"cargo fetch"*) ;; *) did="${did:+$did, }cargo fetch" ;; esac
  done < <(marker_dirs "$id" Cargo.toml)
  while IFS= read -r d; do
    [ -n "$d" ] || continue
    mise_ok "$d" "$log" || continue
    mise_in "$d" mise exec -- flutter pub get --enforce-lockfile >>"$log" 2>&1 || bad=1
    case "$did" in *"flutter pub get"*) ;; *) did="${did:+$did, }flutter pub get" ;; esac
  done < <(marker_dirs "$id" pubspec.yaml)
  # Zig is pre-1.0, so a fetch runs only under a zig the nearest mise.toml
  # pins, never one mise exec would borrow from the PATH or a global config.
  while IFS= read -r d; do
    [ -n "$d" ] || continue
    pd="$ws"; [ -f "$d/mise.toml" ] && pd="$d"
    if plan pinned "$pd" | grep -qx zig; then
      mise_ok "$d" "$log" || continue
      mise_in "$d" mise exec -- zig build --fetch >>"$log" 2>&1 || bad=1
      case "$did" in *"zig build --fetch"*) ;; *) did="${did:+$did, }zig build --fetch" ;; esac
    else
      echo "$d/build.zig.zon: no zig pin in $pd/mise.toml, not fetched" >>"$log"
      case "$did" in *"zig skipped"*) ;; *) did="${did:+$did, }zig skipped (no zig pin)" ;; esac
    fi
  done < <(marker_dirs "$id" build.zig.zon)

  for r in ${refused[@]+"${refused[@]}"}; do
    line "$id" "REFUSED -- $r"; failed=1
  done
  if [ -z "$did" ]; then
    [ "${#refused[@]}" -gt 0 ] || line "$id" "nothing to build"
  elif [ "$bad" = 0 ]; then
    line "$id" "ok ($did)"
  else
    line "$id" "FAILED ($did) -- $log"; failed=1
  fi
done

# ---- 3. the tool descriptors ------------------------------------------------
# Installs what is missing and never removes anything; tools.sh says the rest.
if said="$(bash "$ROOT/scripts/tools.sh" install 2>&1)"; then
  line "tools" "ok ($(printf '%s\n' "$said" | tail -1))"
else
  printf '%s\n' "$said" >"$LOGS/tools-install.log"
  line "tools" "FAILED -- $LOGS/tools-install.log"; failed=1
fi

exit "$failed"
