#!/usr/bin/env bash
# run_status_wrapper.sh <step> <declared-artifact|-> <command...>
# Reports ok only when the command exited 0 and its declared artifact exists.
set -o pipefail
step=$1; artifact=$2; shift 2
log="$step.log"
"$@" 2>&1 | tail -n 40 | tee "$log"
status=${PIPESTATUS[0]}                      # the producer, not tail/tee
[ "$status" -eq 0 ] || { echo "FAIL $step: exit $status (log $log)" >&2; exit "$status"; }
if [ "$artifact" != "-" ] && [ ! -e "$artifact" ]; then
  echo "FAIL $step: $artifact missing (log $log)" >&2; exit 1
fi
echo "OK $step"
