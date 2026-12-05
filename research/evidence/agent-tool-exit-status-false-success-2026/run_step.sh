#!/usr/bin/env bash
# Run a step so that its reported status cannot disagree with its log.
# Usage: run_step.sh <artifact-path> <log-path> <command...>
# Exits with the command's own status; prints a machine-readable result line.
set -u
artifact="$1"; log="$2"; shift 2
{
  echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) :: $*"
  "$@"            # no pipe: stdout/stderr go to the log by redirection only
  status=$?
  echo "=== exit=$status"
} >>"$log" 2>&1
[[ -e "$artifact" ]] || { echo "step_missing_artifact artifact=$artifact log=$log"; exit "${status:-1}"; }
(( status == 0 )) || { echo "step_failed exit=$status log=$log"; exit "$status"; }
echo "step_ok artifact=$artifact log=$log"
exit 0
