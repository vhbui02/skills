#!/usr/bin/env bash
set -euo pipefail

# NOTE: This is a dev-only script, intended for use by maintainers of this repo.
# It is not a supported installer. Modifications to it, or requests for
# modifications, will not be approved.
#
# Links all skills in the repository into the local skill directories used by
# each agent harness:
#   - ~/.claude/skills: Claude Code
#   - ~/.codex/skills: Codex
#   - ~/.gemini/config/skills: Antigravity
#   - ~/.pi/agent/skills: Pi
# Each entry is a symlink into this repo, so a `git pull` is all that's needed
# to keep installed skills up to date.
#
# Usage:
#   link-skills.sh [-s|--skills skill1,skill2,...] [-h|--help]

REPO="$(cd "$(dirname "$0")/.." && pwd)"
GLOBAL_SKILL_DIR="$HOME/.agents/skills"
CLAUDE_SKILL_DIR="$HOME/.claude/skills"
CODEX_SKILL_DIR="$HOME/.codex/skills"
ANTIGRAVITY_SKILL_DIR="$HOME/.gemini/config/skills"
PI_SKILL_DIR="$HOME/.pi/agent/skills"
DESTS=("$GLOBAL_SKILL_DIR")

usage() {
  cat <<'EOF'
Usage: link-skills.sh [-s|--skills skill1,skill2,...] [-h|--help]

Options:
  -s, --skills LIST  Comma-separated list of skill names to link (e.g. ask,eli5,research).
                     If omitted, links all skills outside deprecated/ and misc/.
  -h, --help         Show this help message and exit.
EOF
}

SKILLS_CSV=""
while [ $# -gt 0 ]; do
  case "$1" in
    -s|--skills)
      if [ $# -lt 2 ] || [ -z "$2" ]; then
        echo "error: $1 requires a comma-separated list of skill names." >&2
        usage >&2
        exit 1
      fi
      SKILLS_CSV="$2"
      shift 2
      ;;
    --skills=*)
      SKILLS_CSV="${1#*=}"
      if [ -z "$SKILLS_CSV" ]; then
        echo "error: --skills requires a comma-separated list of skill names." >&2
        usage >&2
        exit 1
      fi
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

# Collect the repo's skills once, link into every destination. `deprecated/`
# is retired, and `misc/` is kept around but rarely used and not promoted (see
# each bucket's own README): neither belongs in a daily-driver skill
# directory, so both are skipped here, same as everywhere else non-promoted
# skills are kept out. `in-progress/` IS still linked: it's public on purpose,
# feedback wanted, and this local install is exactly where that feedback loop
# runs.
srcs=()
if [ -n "$SKILLS_CSV" ]; then
  declare -A all_skills=()
  while IFS= read -r -d '' skill_md; do
    dir="${skill_md%/*}"
    all_skills["${dir##*/}"]="$dir"
  done < <(find "$REPO/skills" -name SKILL.md -not -path '*/node_modules/*' -print0)

  declare -A seen=()
  IFS=',' read -r -a requested_skills <<< "$SKILLS_CSV"
  for raw_name in "${requested_skills[@]}"; do
    # Trim leading and trailing whitespace.
    name="${raw_name#"${raw_name%%[![:space:]]*}"}"
    name="${name%"${name##*[![:space:]]}"}"
    [ -z "$name" ] && continue
    [ -n "${seen[$name]+x}" ] && continue
    seen["$name"]=1

    if [ -n "${all_skills[$name]+x}" ]; then
      srcs+=("${all_skills[$name]}")
    else
      echo "warning: skill '$name' not found in $REPO/skills, skipping" >&2
    fi
  done

  if [ "${#srcs[@]}" -eq 0 ]; then
    echo "error: no matching skills found for: $SKILLS_CSV" >&2
    exit 1
  fi
else
  # Exclude handoff-to-codex from default linking; it is installed as an
  # Antigravity plugin instead of a loose symlink so it does not shadow the plugin.
  while IFS= read -r -d '' skill_md; do
    srcs+=("${skill_md%/*}")
  done < <(find "$REPO/skills" -name SKILL.md -not -path '*/node_modules/*' -not -path '*/deprecated/*' -not -path '*/misc/*' -not -path '*/handoff-to-codex/*' -print0)
fi

for DEST in "${DESTS[@]}"; do
  # If $DEST is a symlink that resolves into this repo, we'd end up writing the
  # per-skill symlinks back into the repo's own skills/ tree. Detect and bail
  # out instead of polluting the working copy.
  if [ -L "$DEST" ]; then
    resolved="$(readlink -f "$DEST")"
    case "$resolved" in
      "$REPO"|"$REPO"/*)
        echo "error: $DEST is a symlink into this repo ($resolved)." >&2
        echo "Remove it (rm \"$DEST\") and re-run; the script will recreate it as a real dir." >&2
        exit 1
        ;;
    esac
  fi

  mkdir -p "$DEST"

  for src in "${srcs[@]}"; do
    name="${src##*/}"
    # exception: Antigravity provides these skills itself.
    if [[ "$DEST" == "$ANTIGRAVITY_SKILL_DIR" && ( "$name" == "grill-me" || "$name" == "grilling" ) ]]; then
      continue
    fi

    # exception: handoff-to-codex is installed as an Antigravity plugin instead
    # of a loose symlink so it does not shadow the plugin.
    if [[ "$name" == "handoff-to-codex" ]]; then
      continue
    fi

    target="$DEST/$name"

    if [ -e "$target" ] && [ ! -L "$target" ]; then
      rm -rf "$target"
    fi

    ln -sfn "$src" "$target"
    echo "linked $name -> $src ($DEST)"
  done
done
