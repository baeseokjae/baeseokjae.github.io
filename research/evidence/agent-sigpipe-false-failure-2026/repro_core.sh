#!/bin/bash
# Minimal reproduction written and executed during the write stage on 2026-12-22.
# It reproduces the two headline numbers of the pipeline-status table, not the 38-cell matrix.
#   bash repro_core.sh            -> reported=0   pipestatus=[141 0]   (pipefail off, the default)
#   bash repro_core.sh pipefail   -> reported=141 pipestatus=[141 0]
# Note: `exec >` must cover the whole pipeline, or the producer's stderr is lost.
[ "${1:-}" = pipefail ] && set -o pipefail
exec 3>&1
exec >out.txt 2>err.txt
seq 1 2000000 | head -n 1
printf 'reported=%s pipestatus=[%s] out_bytes=%s\n' \
  "$?" "${PIPESTATUS[*]}" "$(wc -c <out.txt)" >&3
