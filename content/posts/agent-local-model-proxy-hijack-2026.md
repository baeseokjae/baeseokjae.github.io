---
title: "Ollama Works in Your Terminal but Not in the Agent: The Proxy That Captures localhost"
date: 2026-12-10T13:08:00+00:00
description: "262 loopback requests on one Linux host: with HTTP_PROXY set and no NO_PROXY, curl, urllib and requests send a model request for 127.0.0.1 to the proxy while Node fetch goes direct, and the three clients fail with three different error texts."
draft: false
tags:
  - ollama localhost proxy
  - http_proxy no_proxy
  - agent connection refused
  - python requests proxyerror
  - node fetch proxy environment
  - local llm agent debugging
schema: schema-agent-local-model-proxy-hijack-2026
cover:
  image: /images/agent-local-model-proxy-hijack-2026-presentation.png
  alt: "Routing diagram: curl, python urllib and requests send the request for 127.0.0.1:11434 to the proxy on port 18899 and receive HTTP 200 with an empty model list, while Node 24 fetch's default configuration reaches the model server and returns the model list."
  caption: "Where each client's GET for http://127.0.0.1:18434/api/tags landed, from the 262-request matrix; the lower panel gives the three error texts when the proxy port was closed. Derived from matrix.csv in the evidence bundle."
  relative: false
  hidden: false
images:
  - /images/agent-local-model-proxy-hijack-2026-presentation.png
lastmod: 2026-12-10T13:28:20Z
---

The model server is running. `ollama list` in one terminal shows the models. Then the agent reports that no models are installed, or the tool call dies with `Connection refused` against an address that is plainly listening, or `curl http://127.0.0.1:11434/api/tags` fails with exit 7 and `HTTP 000` while a Node-based tool in the same shell talks to the same port without complaint.

None of those messages mention a proxy, and that is the point. On this Linux host, with `HTTP_PROXY` and `http_proxy` exported and no `NO_PROXY`, `curl`, CPython's `urllib` and `requests` each sent a request for `http://127.0.0.1:18434/api/tags` to a proxy on a different port. Node 24's `fetch` sent the same request straight to the target. One shell, two behaviours, decided by which HTTP client the tool happens to use.

That split is worth measuring rather than guessing about, because the diagnosis changes what you fix: the environment that starts the process, the client library, or the model server. This article reports a 262-request loopback experiment that separates those three.

## The one-line check that should come before any model debugging

```
env | grep -i proxy
```

If that prints anything containing a host and port that is not your model server, the next question is not "is Ollama up" but "where did this request go". The two answers are cheap to distinguish: a proxy on a reachable port answers with its own body or its own 502, a proxy on a closed port produces a connect error against the proxy's port, and a request that actually reached `11434` produces the model list.

The rest of this piece is the measured version of that reasoning: which client obeys which variable, which error text names the proxy, and which `NO_PROXY` spelling is narrow enough to keep and wide enough to cover every client in the process tree.

## What the clients document, and what they do not

All three non-Node clients document proxy environment support without any loopback exception. libcurl's environment page says that for a URL it "first extracts the scheme part from the URL and checks if there is a given proxy set for that in its corresponding environment variable", and that "These proxy variables are also checked for in their uppercase versions, except the http_proxy one which is only used lowercase" ([libcurl env](https://curl.se/libcurl/c/libcurl-env.html)). Requests states that unless overridden per request it "relies on the proxy configuration defined by standard environment variables `http_proxy`, `https_proxy`, `no_proxy`, and `all_proxy`", with uppercase variants also supported ([Requests advanced usage](https://requests.readthedocs.io/en/latest/user/advanced/)). CPython says that "if proxy settings are detected (for example, when a `*_proxy` environment variable like `http_proxy` is set), `ProxyHandler` is default installed and makes sure the requests are handled through the proxy" ([urllib.request](https://docs.python.org/3/library/urllib.request.html)).

Read those three sentences together and the design is clear: the proxy is chosen by URL scheme, not by destination address. Nothing in the documented default says "but not for 127.0.0.1". The exclusion mechanism is `no_proxy`, which is why the spelling of that variable ends up mattering more than the proxy address itself.

Node is the outlier in the other direction. `NODE_USE_ENV_PROXY=1` is documented as: "When enabled, Node.js parses the HTTP_PROXY, HTTPS_PROXY and NO_PROXY environment variables during startup, and routes requests through the specified proxy" ([Node.js CLI](https://nodejs.org/api/cli.html)). The same page marks the option as added in v24.0.0 and v22.21.0, and says the `--use-env-proxy` flag is equivalent. The flag being opt-in is the whole story of the Node column below: an unmodified `fetch` on this build ignores the variables entirely.

## The measurement

A fake Ollama endpoint on `127.0.0.1:18434` returned a realistic `/api/tags` body listing one model. A recording HTTP proxy on `127.0.0.1:18899` logged the absolute request target and the `Host` header and answered either `200 {"models":[]}` or a 502 HTML page. A third address, `127.0.0.1:18898`, was closed and used as the dead proxy. Every cell is one `GET` to `http://<host>:18434/api/tags`; landing is decided by before-and-after line counts in the two server-side hit logs, not by what the client printed.

Five client arms were used: curl 8.5.0, CPython 3.12 `urllib`, requests 2.34.2, Node v24.24.0 `fetch`, and the same Node `fetch` with `NODE_USE_ENV_PROXY=1`. The main matrix crossed those arms with two host spellings (`127.0.0.1`, `localhost`), five environment cases (live proxy answering 200, live proxy answering 502, dead proxy, `NO_PROXY=127.0.0.1,localhost`, no proxy variables), and three replications. A grammar batch added five `NO_PROXY` spellings, and a case batch separated uppercase-only from lowercase-only variables. The run recorded 262 requests: 114 landed on the target, 92 on the proxy, and 56 reached neither. All replications inside a cell agreed.

| client | no proxy vars | proxy on 18899 answers 200 | proxy answers 502 | proxy port closed | `NO_PROXY=127.0.0.1,localhost` |
|---|---|---|---|---|---|
| curl 8.5.0 | target body | proxy body `{"models":[]}`, HTTP 200, exit 0 | proxy HTML, HTTP 502, exit 0 because `-f` was not used | exit 7, HTTP 000 | target body |
| urllib 3.12 | target body | proxy body | `HTTPError 502` | `URLError` Errno 111 | target body |
| requests 2.34.2 | target body | proxy body | 502 response body | `ProxyError` naming 127.0.0.1:18898 | target body |
| Node 24 fetch, default | target body | target body | target body | target body | target body |
| Node 24 fetch, `NODE_USE_ENV_PROXY=1` | target body | proxy dialled, request cancelled | proxy dialled, request cancelled | `ECONNREFUSED 127.0.0.1:18898` | target body |

Two details in that table are the ones an operator can act on.

The first is the proxy's log line. For the curl cell it reads `request_target: http://127.0.0.1:18434/api/tags`, `host: 127.0.0.1:18434`, `absolute_form: true`. The proxy did not receive a request for itself; it received the loopback URL in absolute form and was expected to fetch it. That is what an HTTP forward proxy does, and it is why a proxy on a developer laptop or in an egress gateway can accept the connection and still return something that is not your model list.

The second is the body. When the proxy answered 200 with `{"models":[]}`, the response was a syntactically valid Ollama tag list with zero models. curl exited 0. Nothing failed at the HTTP layer. A client that parses `/api/tags` and reports `len(models) == 0` will tell the operator there are no models installed, while the real server on 11434 holds a model. This is the silent case: no error text at all, and the diagnosis usually starts in the wrong place, at the model store or the pull command.

## Three clients, three failure texts for one dead proxy

With the proxy port closed and both variables still set, the same URL produced three different messages. curl 8.5.0 printed `curl: (7) Failed to connect to 127.0.0.1 port 18898 after 0 ms: Couldn't connect to server` and exited 7 with HTTP code 000. `urllib` raised `URLError: <urlopen error [Errno 111] Connection refused> (reason=[Errno 111] Connection refused)`. requests raised `ProxyError: HTTPConnectionPool(host='127.0.0.1', port=18898): Max retries exceeded with url: http://127.0.0.1:18434/api/tags (Caused by ProxyError('Unable to connect to proxy', NewConnectionError(...)))`.

Only the third names both addresses. The curl and urllib texts name the proxy's port in the socket error, which is the useful clue if you know the proxy port and useless if you do not, because `Connection refused` is exactly what a stopped model server produces too. That equivalence was checked directly: with no proxy variables set at all, a closed loopback port produced `curl: (7) Failed to connect to 127.0.0.1 port 18997 after 0 ms: Couldn't connect to server` with `http_code=000`, and `urllib` raised `URLError(ConnectionRefusedError(111, 'Connection refused'))`. The errno does not identify the culprit; the port in the message does.

Note also what curl did not do: with `-f` absent, the 502 case exited 0. A wrapper that checks only the exit status treats a proxy error page as a successful fetch and hands the HTML to the JSON parser, which is the next confusing error in the chain.

## Which NO_PROXY spelling each client actually honours

The grammar batch asked the narrow question: given that the proxy is live, which spellings send the request direct, separately for each host spelling. "Direct" means the target logged a hit; "proxy" means the proxy did.

| `NO_PROXY` value | curl 127.0.0.1 | curl localhost | requests 127.0.0.1 | requests localhost | urllib 127.0.0.1 | urllib localhost |
|---|---|---|---|---|---|---|
| `127.0.0.1` | direct | proxy | direct | proxy | direct | proxy |
| `localhost` | proxy | direct | proxy | direct | proxy | direct |
| `.localhost` | proxy | direct | proxy | direct | proxy | direct |
| `127.0.0.0/8` | direct | proxy | direct | proxy | proxy | proxy |
| `127.0.0.1:18434` | proxy | proxy | proxy | proxy | direct | proxy |

The only spelling in that table that covers both host spellings for all three clients is the pair `127.0.0.1,localhost`. Each single entry covers one spelling and leaves the other captured. `.localhost` behaves like `localhost`, so it never helps a numeric address. The CIDR block works for curl and requests but not for `urllib`, which kept sending to the proxy for both spellings. The host-and-port form is the reverse: only `urllib` accepted it, and it did nothing for `127.0.0.1` under curl or requests.

That asymmetry is the practical hazard. A team that writes `NO_PROXY=127.0.0.1` to cover the numeric address leaves every `localhost` client exposed, and a codebase that mixes `127.0.0.1:11434` and `localhost:11434` in config files will hit it. The measured safe default is the pair, written once in the environment that starts the process.

The Node arms in the grammar batch could not be scored the same way, because the default arm never dials the proxy and the `NODE_USE_ENV_PROXY=1` arm fails at the fixture's missing `CONNECT` handler for any cell it does not bypass. Where it reached the target, the evidence still shows it honoured `127.0.0.1`, `localhost`, `.localhost` and the `host:port` form for the matching spelling, and did not treat an unmatched spelling as a bypass.

## The case trap and the opt-in

Variable case is not cosmetic. With only `HTTP_PROXY` set, curl went to the target; with only `http_proxy` set, it went to the proxy. That is the documented libcurl behaviour for the http scheme, and it was reproduced for both host spellings. requests and `urllib` honoured the uppercase-only arm and the lowercase-only arm equally, which matches their documentation.

So a curl wrapper can appear immune to a proxy that a Python SDK in the same container obeys, purely because the image exports only the uppercase name. Debugging from the curl result alone will point at the model server.

Node sits outside this argument in a different way. On this build, the default arm ignored `HTTP_PROXY`, `http_proxy` and a dead proxy address in every case: all five environment columns in the matrix show a direct hit on the target. Setting `NODE_USE_ENV_PROXY=1` changed the destination, proven by the dead-proxy cell, which failed with `TypeError: fetch failed cause=ECONNREFUSED: connect ECONNREFUSED 127.0.0.1:18898` rather than reaching 11434. That is the cell to quote when someone says "Node ignores proxies"; the correct statement is "Node ignores them unless the opt-in is set", and a harness image that sets it for egress can therefore capture loopback too.

The live-proxy Node cells ended in `TypeError: fetch failed cause=Error: Request was cancelled.` with no request logged at the target or the proxy. The fixture proxy had no `CONNECT` handler, so this experiment cannot say what Node renders as a body through a working proxy. It can say that the destination changed.

## Decision table

| situation | what to set | why |
|---|---|---|
| curl or a shell wrapper calling `127.0.0.1:11434` | `NO_PROXY=127.0.0.1,localhost` in the wrapper's environment, and check whether only `http_proxy` (lowercase) is exported | curl ignores uppercase `HTTP_PROXY` for http, and a single-entry `NO_PROXY` misses one spelling |
| Python with requests or urllib | the same pair; construct the `urllib` opener after the environment is final | both honour uppercase and lowercase, and `urllib` reads proxy settings when the opener is built |
| Node 24 tool | no bypass needed unless `NODE_USE_ENV_PROXY=1` or `--use-env-proxy` is set anywhere in the image or CLI | the default ignores the variables; the opt-in does not |
| systemd unit, container entrypoint, CI image | `Environment=NO_PROXY=127.0.0.1,localhost` in the unit or `ENV NO_PROXY=...` in the image | a fix in an interactive shell does not reach the service that runs the agent |
| a client behind a corporate proxy that must still reach loopback | the pair, plus a client-side check of the proxy's own log | with a reachable proxy the failure can be a valid-looking empty model list |

The last row deserves emphasis. The expensive version of this bug is not the refused connection; it is the 200 with the wrong body, because a wrapper that retries on exceptions will not retry, and a health check that asserts HTTP 200 will pass.

## Ruling the proxy out, and what remains

The clean test is to make the client print the address it connected to, or to read the destination's own log. If the request provably arrived at `11434`, the proxy is not the cause, and the remaining failures are ordinary ones: a single-slot server queueing behind another request, a request that timed out after it was accepted, or a long prefill that a watchdog reads as a hang. Those are covered by [the local API integration guide](https://baeseokjae.github.io/posts/ollama-api-local-llm-integration-developer-guide-2026/), [the concurrent-session measurement](https://baeseokjae.github.io/posts/local-llm-concurrent-agent-sessions-2026/), [the abandoned-request cost piece](https://baeseokjae.github.io/posts/ollama-abandoned-request-cost-2026/) and [the stall watchdog note](https://baeseokjae.github.io/posts/local-agent-stall-watchdog-2026/). This article only covers the step before those: whether the bytes were aimed at the model at all.

The context in which the capture is most likely to be created is an egress gateway or sandboxed agent harness that sets proxy variables for outbound traffic and also expects the agent to reach a local model runtime, the pattern described in [the OneCLI harness review](https://baeseokjae.github.io/posts/onecli-sandboxed-agent-harness-teams/). In that setup the proxy is deliberate and correct for the internet; the loopback bypass is the missing line.

## Limits of this measurement

Everything here comes from one Linux host with one version per client: curl 8.5.0, CPython 3.12, requests 2.34.2, Node v24.24.0. The probe did not record a patch-level interpreter version; the only version evidence in the run logs is the user agent `Python-urllib/3.12`. A SOCKS proxy, a PAC file, a transparent interceptor or a TLS-terminating gateway changes both the body and the error text, and none was tested. The proxy bodies were synthetic, so the article reports what each client printed and does not claim how a particular SDK renders `{"models":[]}`. The Node through-proxy body path is unresolved for the reason given above. Windows treats environment variable names case-insensitively, so the uppercase/lowercase result does not transfer there.

Within those limits, the check is one command and the fix is one variable. The order that saves time is: look for proxy variables, read the port in the error text, then decide whether you are debugging the client's route or the server.

## Evidence

The probe driver, the target and proxy fixture, the 262-row request table and the method note are in the site repository, and the run is reproducible from the first four files with `PROBE_LOG_DIR` and `PROBE_OUT_DIR` pointing at empty directories:

- [probe.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-local-model-proxy-hijack-2026/probe.py)
- [proxy_fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-local-model-proxy-hijack-2026/proxy_fixture.py)
- [matrix.csv](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-local-model-proxy-hijack-2026/matrix.csv)
- [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-local-model-proxy-hijack-2026/method.md)
- [closed-port-check.txt](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-local-model-proxy-hijack-2026/closed-port-check.txt) — the supplementary baseline check with no proxy variables set, run at 13:08:45 UTC the same day

The experiment ran on 2026-12-10 between 12:37 and 12:42 UTC on a loopback-only interface with no external requests.
