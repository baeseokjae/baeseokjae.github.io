# Fixture: twenty seeded defects in five classes

Companion to `content/posts/ai-review-seeded-defect-audit-2026.md`.

    python3 generate.py   # rewrites base/, patches/ and manifest.json
    python3 verify.py     # applies each patch to a TMPDIR copy and runs the probes

`base/` is the clean tree: a five-module Python order service plus
`probes.py`, which holds one behaviour probe per defect. `patches/` holds
twenty unified diffs, each touching exactly one hunk in one file.
`manifest.json` is the answer key: id, class, file, line span in the patched
file, expected severity, diff sha256 and patch path.

`verify.py` requires that the clean tree passes all twenty probes, that every
patch applies with `patch -p1`, that each diff has exactly one hunk, and that
each patch flips its own probe from passing to failing. It writes
`verification.json`, including any collateral probe failures - probes share a
service, so a patch can fail more than its own probe.

No defect here came from a real repository and no AI reviewer was run against
this fixture by its authors. Synthetic defects are easier than real ones; the
score a reader obtains is a floor on this fixture only.
