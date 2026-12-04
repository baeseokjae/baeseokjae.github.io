# Privacy and provenance review - ollama-quant-level-tool-call-fidelity-2026

Review performed: 2026-11-24T13:06:34.649144Z (UTC), by the research run that produced this directory (BLO-5410 r1).
Scope: every file in this directory, scanned before publication as reproducible first-party assets.

## Provenance
All files here are original first-party material produced by this project: the fixture, the two
scripts, the raw JSONL, the scored summary and the control record. No third-party document, page
text or model output from another project is stored here. Third-party sources cited by the article
(references S1-S8 in research/ollama-quant-level-tool-call-fidelity-2026.json) are recorded only as
URL plus excerpt in the private research brief; no fetched page content is redistributed here.

## Automated scan
Patterns searched: API keys, secrets, tokens, passwords, bearer headers, email addresses, absolute
home paths, loopback hosts. Result:

- No credential, token, API key, password or bearer header in any file.
- No personal data, no email address, no user or customer content. The fixture ticket text is
  invented ("Dana", "Login fails") for the nested-object case.
- Two matches recorded and accepted: `quant_toolcall_pilot.py` and `score_pilot.py` contain an
  absolute workspace path (`/home/ubuntu/blog-automation/workspaces/.../tree`) and the harness posts
  to `http://127.0.0.1:11434` (the loopback Ollama port). Neither is sensitive: the path reveals no
  user identity beyond the host account, and the loopback URL is the plain default Ollama endpoint
  every reader already has. Both are documented rather than stripped, because editing a script that
  produced committed measurements would invalidate the record it belongs to.
- `control_check.txt` contains the model's chat template and parameter blob hashes plus config
  values (751.63M params, ctx 40960, Q4_K_M/Q8_0/F16). That is model metadata, not third-party prose.

## Reproducibility statement
A reader can re-run this on CPU-only hardware. They must pull `qwen3:0.6b`, `qwen3:0.6b-q8_0` and
`qwen3:0.6b-fp16` themselves (the two non-Q4 arms are no longer installed here) and accept that
absolute paths in the scripts are workspace-specific and may need adjusting. No network service
other than the local Ollama daemon is contacted.

## Verdict
Approved for publication as first-party reproducibility assets.

## Re-inspection 2026-12-04 (pre-publication re-verification, r2)

Scope: all eight files above, re-read byte-for-byte before this directory was re-submitted for
independent review. This section records a second inspection; it does not replace the
2026-11-24 review, and no measurement file was altered.

- **Origin, checked per file:** `quant_toolcall_pilot.py`, `score_pilot.py` and
  `fixture_pilot.json` were authored for this article in this workspace; `pilot_raw.jsonl` and
  `control_check.txt` are the harness's own 2026-11-11 output; `pilot_summary.json` is this
  project's scorer output, and re-running `score_pilot.py` on the unchanged `pilot_raw.jsonl`
  reproduces every per-model count, interval bound, per-request verdict and the wall-time
  summary exactly (only `generated_at` differs). No file is a copy of third-party text or of
  another project's measurement.
- **Privacy, checked per file:** no API key, token, password, bearer header, email address or
  customer/user content. The only person-like strings are the invented fixture values `Dana`,
  `Login fails`, `platform`. Two accepted, documented matches remain: the absolute workspace
  path in the two scripts (`/home/ubuntu/blog-automation/workspaces/<job>/tree`) and the
  loopback Ollama endpoint `http://127.0.0.1:11434`. The path names a host account and a job
  directory, not a person; the endpoint is the default local daemon address.
- **Hashes:** every entry in `SHA256SUMS.txt` was re-verified and the manifest was regenerated
  after the two README corrections below. The receipt records those exact digests.
- **README corrections made in r2 (documentation only):** the top summary no longer says the
  parameter hash is identical for all three tags (it is identical for Q4_K_M and Q8_0; F16 is
  `8c53b93185...`), and the closing verdict now states the measured 2/4 vs 3/4 instead of
  "3/4 each". Both corrections match `control_check.txt` and `pilot_summary.json`.
- **No new promises:** the article's reproduce section is unchanged; readers still need to pull
  the two removed tags themselves, and the workspace paths in the scripts remain documented
  rather than rewritten.

Verdict: approved again for publication as first-party reproducibility assets, under the
digests recorded in `SHA256SUMS.txt` and in `quality/reviews/ollama-quant-level-tool-call-fidelity-2026.json`.

## Documentation-only corrections 2026-12-04 (r3 review rework)

Scope: `README.md` (and this section) only. No measurement file - `pilot_raw.jsonl`,
`pilot_summary.json`, `control_check.txt`, `fixture_pilot.json` - and no script, article, schema
or cover was altered; those digests are unchanged. The r2 review's correction request named two
README statements, and the same claim class surfaced a third lead-in phrase; all three were
corrected to match the raw record:

- **"What was actually run", model lead-in:** it read "Models, all the same weights at three quant
  levels", which is contradicted two lines later by the F16 parameter hash. It now reads "three
  published quant tags of the same 0.6B family", and the hash bullet below keeps the confound
  explicit.
- **"Files" table, `control_check.txt` row:** it read "proof that only the weights differ between
  the three tags". `control_check.txt` shows the chat-template hash is identical for all three
  tags, and the parameter hash is identical only for Q4_K_M and Q8_0 (`15cf2525...`); F16 carries
  `8c53b931...`. The row now states exactly that and flags F16 as a confounded arm.
- **"What was actually run", cost line:** it read "Measured cost: ~46 s per Q4_K_M request" and
  derived ~55 minutes for the 72-request matrix. The recorded wall times in `pilot_raw.jsonl`
  and `pilot_summary.json` are n=12, mean 21.61 s, max 41.99 s, with the four Q4_K_M requests at
  7.17-30.20 s. The line now quotes those figures, derives ~26 minutes at the measured mean, and
  labels 46 s as the pre-run feasibility-probe estimate it was.

`SHA256SUMS.txt` was regenerated for the two edited documents; the measurement and script digests
in it are unchanged. These edits add no file, no data and no new external link, so the privacy
verdict above still applies.
