#!/usr/bin/env bash
# Symlink dockit's skills into the directories agents discover.
# ~/.claude/skills and ~/.agents/skills together cover Claude Code, Cursor,
# Codex, GitHub Copilot and Gemini CLI -- Cursor reads .claude/skills (both
# project- and home-rooted) for compatibility as well as its own .agents/
# paths.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOME_DIR="$HOME"
TARGET=""
MODE="user"
DRY_RUN=0
FORCE=0
UNINSTALL=0

while [ $# -gt 0 ]; do
  case "$1" in
    --home)      HOME_DIR="$2"; shift 2 ;;
    --target)    TARGET="$2"; shift 2 ;;
    --project)   MODE="project"; shift ;;
    --dry-run)   DRY_RUN=1; shift ;;
    --force)     FORCE=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help)
      echo "usage: install.sh [--project] [--target DIR] [--home DIR]"
      echo "                  [--dry-run] [--force] [--uninstall]"
      exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

if [ "$MODE" = "project" ]; then
  BASE="${TARGET:-$PWD}"
else
  BASE="$HOME_DIR"
fi
ROOTS=("$BASE/.claude/skills" "$BASE/.agents/skills")

for dest_root in "${ROOTS[@]}"; do
  [ "$DRY_RUN" -eq 1 ] || mkdir -p "$dest_root"
  for skill in "$ROOT"/skills/*/; do
    name="$(basename "$skill")"
    dest="$dest_root/$name"

    if [ "$UNINSTALL" -eq 1 ]; then
      if [ -L "$dest" ]; then
        [ "$DRY_RUN" -eq 1 ] && echo "would remove $dest" || rm "$dest"
      fi
      continue
    fi

    if [ "$DRY_RUN" -eq 1 ]; then
      echo "would link $name -> $dest"
      continue
    fi
    if [ -e "$dest" ] && [ ! -L "$dest" ]; then
      if [ "$FORCE" -eq 1 ]; then rm -rf "$dest"
      else echo "skipping $dest (exists and is not a symlink; use --force)" >&2
           continue
      fi
    fi
    ln -sfn "${skill%/}" "$dest"
    echo "linked $name -> $dest"
  done
done

if [ "$UNINSTALL" -eq 0 ] && [ "$DRY_RUN" -eq 0 ]; then
  echo
  echo "Installed. Restart your agent so it rediscovers skills."
fi
