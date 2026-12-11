# Evidence: agent-local-model-proxy-hijack-2026

Run: Paperclip run 7c5270d0-4214-489b-ad5f-2c8af80745cb, 2026-12-10T12:37Z-12:42Z UTC.
Host: Oracle Linux, 2 vCPU / 11.6 GiB, CPython 3.12 (urllib), curl 8.5.0 (aarch64, OpenSSL 3.0.13),
Node v24.24.0, requests 2.34.2. All sockets bound to 127.0.0.1. No internet access, no paid
tooling, no external requests.

## What was measured

A fake Ollama endpoint (`/api/tags`) on 127.0.0.1:18434 returns a realistic one-model body
(qwen2.5-coder:7b). A recording HTTP proxy on 127.0.0.1:18899 logs the request target and Host
header and answers 200 with `{"models":[]}` (mode `ok`) or 502 with an HTML body (mode `bad`).
A third port 127.0.0.1:18898 is closed and used as the "dead proxy". Each cell is one HTTP GET to
`http://<host>:18434/api/tags`; request landing is decided by before/after line counts in
target.jsonl and proxy.jsonl, so a client that never opens a socket is distinguishable from one
that reaches the wrong server.

Matrix: 5 client arms (curl, urllib, requests, node fetch default, node fetch with
NODE_USE_ENV_PROXY=1) x 2 host spellings (127.0.0.1, localhost) x 5 environment cases (live proxy
200, live proxy 502, dead proxy, NO_PROXY=127.0.0.1,localhost, no proxy env) x 3 replications =
150 requests, plus a NO_PROXY grammar batch (5 spellings x 4 clients x 2 hosts x 2 reps = 80) and
an upper/lowercase variable-case batch (2 cases x 4 clients x 2 hosts x 2 reps = 32).
262 data rows plus one header line.

Files:
- `probe.py` driver (in-process urllib/requests, subprocess curl/node), writes matrix.csv
- `proxy_fixture.py` target + recording proxy
- `matrix.csv` one row per request: landed_on, target_hits, proxy_hits, http_code, exit_code,
  outcome, body_kind, exact error_text, wall_ms, env_summary
- `proxy.jsonl`, `target.jsonl` server-side hit logs (92 proxy hits, 114 target hits)

Reproduce: `PROBE_LOG_DIR=<dir>/logs PROBE_OUT_DIR=<dir>/out python probe.py` with the two
modules in the same directory. Log files must not exist beforehand; delete them between runs.

## Results (all replications agreed within every cell)

| client | loopback honoured HTTP_PROXY? | live proxy 200 | live proxy 502 | dead proxy | NO_PROXY std |
|---|---|---|---|---|---|
| curl 8.5.0 | yes (lowercase only) | proxy body `{"models":[]}` | 502 HTML, exit 22 with -f omitted: HTTP 502 | exit 7, HTTP 000, "Couldn't connect to server" port 18898 | direct, target body |
| urllib 3.12 | yes | proxy body | HTTPError 502 | URLError [Errno 111] Connection refused | direct |
| requests 2.34.2 | yes | proxy body | 502 response body | ProxyError naming 127.0.0.1:18898 | direct |
| node fetch 24.24 default | no | direct, target body | direct | direct | direct |
| node fetch NODE_USE_ENV_PROXY=1 | yes (dials proxy port) | `TypeError: fetch failed cause=Error: Request was cancelled.` (fixture has no CONNECT handler; see limitations) | same | ECONNREFUSED 127.0.0.1:18898 | direct |

NO_PROXY grammar (client x hostname x spelling; "direct" = target hit, "proxy" = captured):

| spelling | curl 127.0.0.1 | curl localhost | requests 127.0.0.1 | requests localhost | urllib 127.0.0.1 | urllib localhost |
|---|---|---|---|---|---|---|
| 127.0.0.1 | direct | proxy | direct | proxy | direct | proxy |
| localhost | proxy | direct | proxy | direct | proxy | direct |
| .localhost | proxy | direct | proxy | direct | proxy | direct |
| 127.0.0.0/8 | direct | proxy | direct | proxy | proxy | proxy |
| 127.0.0.1:18434 | proxy | proxy | proxy | proxy | direct | proxy |

Variable case (no NO_PROXY): uppercase HTTP_PROXY alone reaches the target for curl (8.5.0 uses
only lowercase http_proxy for the http scheme) but is honoured by urllib and requests; lowercase
http_proxy alone is honoured by all three.

## Limitations

- One host, one OS, one version per client. The probe did not capture `sys.version`; the only
  interpreter version in the run records is the user agent `Python-urllib/3.12`. A TLS-terminating, transparent, SOCKS or PAC proxy
  changes both the body and the error text; none was tested.
- Node's default arm proves the default ignores the variables; the NODE_USE_ENV_PROXY=1 arm
  proves it uses the proxy address (dead-port cell: ECONNREFUSED 127.0.0.1:18898, no direct
  fallback), but its successful path is unresolved here: the fixture proxy has no CONNECT
  handler, so a live-proxy cell ends in "Request was cancelled" without a logged request.
  Do not claim what Node renders as a body through a live proxy.
- urllib reads the proxy configuration when the opener is constructed; a long-lived process that
  builds its opener once caches the first environment it saw. The driver therefore builds a
  fresh opener per call, which is what a per-request client does. An earlier run reused the
  module-level opener and kept talking to a proxy after the variables were removed; that row set
  was discarded and is not in matrix.csv.
- Proxy-returned 200 bodies are the fixture's; no claim is made about how a specific SDK maps
  `{"models":[]}` to a user-visible message beyond what the clients printed (empty model list).
