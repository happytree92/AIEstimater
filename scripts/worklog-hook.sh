#!/usr/bin/env bash
# Worklog hook for Claude Code SessionStart / SessionEnd (DEVELOPER_PLAN §12.3).
#
# Appends one CSV row per event to the file named by ESTIMATOR_WORKLOG_FILE:
#   utc_timestamp,event,session_id,reason,git_branch
#
# - Does nothing unless ESTIMATOR_WORKLOG_FILE is set, so this public repo holds no
#   personal paths. Set the variable in your own environment or local settings only.
# - Never blocks the session: it always exits 0 and never writes to stdout
#   (SessionStart stdout would be added to the model's context).
# - Needs only bash and POSIX tools (no jq or python), so it runs on Linux and macOS.

set -u

main() {
  local file="${ESTIMATOR_WORKLOG_FILE:-}"
  [ -n "$file" ] || return 0

  # Read the hook's JSON input from stdin, with a timeout so we can never hang.
  local input=""
  IFS= read -r -t 5 -d '' input || true

  local event session_id reason cwd branch ts
  event="$(field "$input" hook_event_name)"
  session_id="$(field "$input" session_id)"
  # SessionStart reports "source" (startup/resume/clear/compact); SessionEnd reports "reason".
  reason="$(field "$input" reason)"
  [ -n "$reason" ] || reason="$(field "$input" source)"
  cwd="$(field "$input" cwd)"
  [ -n "$cwd" ] || cwd="${CLAUDE_PROJECT_DIR:-$PWD}"
  # Branch name (works before the first commit too); short SHA when HEAD is detached.
  branch="$(git -C "$cwd" symbolic-ref --short -q HEAD 2>/dev/null ||
    git -C "$cwd" rev-parse --short HEAD 2>/dev/null || true)"
  ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

  event="$(clean "${event:-unknown}")"
  session_id="$(clean "$session_id")"
  reason="$(clean "$reason")"
  branch="$(clean "$branch")"

  mkdir -p "$(dirname "$file")" 2>/dev/null || true
  if [ ! -s "$file" ]; then
    printf 'utc_timestamp,event,session_id,reason,git_branch\n' >>"$file"
  fi
  printf '%s,%s,%s,%s,%s\n' "$ts" "$event" "$session_id" "$reason" "$branch" >>"$file"
}

# field JSON KEY: print the value of a flat string field, or nothing.
field() {
  printf '%s' "$1" | tr -d '\n\r' |
    sed -n "s/.*\"$2\"[[:space:]]*:[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p" | head -n 1
}

# clean VALUE: keep only characters that are safe in an unquoted CSV cell.
clean() {
  printf '%s' "$1" | tr -cd 'A-Za-z0-9._/:-' | cut -c 1-200
}

main >/dev/null 2>&1 || true
exit 0
