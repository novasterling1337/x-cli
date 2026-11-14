#!/usr/bin/env bash
# recent_work_log.sh — the user's own requests from the Hermes state DB, newest first.
#
# Use when a draft, post, or reply claims "what we did recently" and memory is not a
# source of truth. Prints one line per user turn: date | truncated text.
#
#   scripts/recent_work_log.sh [days] [limit]
#   scripts/recent_work_log.sh 14 250
#
# Notes:
#   - messages.timestamp is a REAL unix epoch (there is no created_at column) and
#     messages.content may be NULL, so coalesce it and flatten newlines to keep each
#     turn on one line.
#   - cron prompts, delegation-complete notices and compaction markers are stored as
#     role='user' too. They are scaffolding, not the user's words — read past them.
#   - This is the direct path when session_search returns nothing for recent days.
set -euo pipefail

DAYS="${1:-14}"
LIMIT="${2:-250}"
case "$DAYS" in ''|*[!0-9]*) echo "days must be a number" >&2; exit 2 ;; esac
case "$LIMIT" in ''|*[!0-9]*) echo "limit must be a number" >&2; exit 2 ;; esac

HH="${HERMES_HOME:-$HOME/.hermes}"
DB="$HH/state.db"
[[ -f "$DB" ]] || { echo "no state db at $DB" >&2; exit 1; }

sqlite3 -separator ' | ' "$DB" "
SELECT date(timestamp, 'unixepoch') AS d,
       replace(substr(replace(coalesce(content, ''), char(10), ' '), 1, 160), char(13), ' ')
FROM messages
WHERE role = 'user'
  AND timestamp > strftime('%s', 'now', '-${DAYS} days')
ORDER BY timestamp DESC
LIMIT ${LIMIT};"
