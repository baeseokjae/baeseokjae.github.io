# Scorer feasibility self-test — method and limits

Ran 2026-12-26T21:16:34Z (UTC, server clock). Scope: scorer design only.

1. Built a 6-file synthetic Python sample in $TMPDIR that satisfies all 12 proposed rules.
2. Added app/store_bad.py written to violate as many rules as one module can.
3. Ran `python3 score_selftest.py <dir>` on the clean copy and on the copy with the bad module.

Result: clean baseline 0 violations / 6 files; tree with the bad module 10 violations,
10 distinct rules triggered on that one file (R1, R10, R11, R2, R3, R4, R5, R7, R8, R9).

Not measured: any coding tool, any session, any repeat agreement. This run shows the 12 rules can be scored mechanically;
it says nothing about whether a vendor's agent follows them. Reproduce with the committed score_selftest.py and a local tree.
