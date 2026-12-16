#!/usr/bin/env bash
# Supervisor: deliberately dumb and context-free. It never reads logs, only the
# first line of .orchestrator/status, so nothing can pollute it. Each round is a
# brand-new `claude -p` session (= /clear) that resumes from docs/HANDOFF.md.
# Usage: scripts/supervisor.sh [max_rounds]   (CLAUDE_FLAGS overrides permissions)
set -u
cd "$(dirname "$0")/.."
MAX=${1:-8}
FLAGS=${CLAUDE_FLAGS:---dangerously-skip-permissions}
mkdir -p .orchestrator
for i in $(seq 1 "$MAX"); do
  rm -f .orchestrator/status
  echo "[supervisor] round $i/$MAX"
  # shellcheck disable=SC2086
  claude -p "$(cat scripts/orchestrator_prompt.md)" $FLAGS > ".orchestrator/round-$i.log" 2>&1
  s=$(head -1 .orchestrator/status 2>/dev/null || echo BLOCKED)   # no status = crashed: stop, don't loop
  echo "[supervisor] round $i -> $s"
  [ "$s" = CONTINUE ] || exit 0
done
echo "[supervisor] hit max rounds"
