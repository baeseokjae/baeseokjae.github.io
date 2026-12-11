"""Loopback-only fixture: a fake Ollama /api/tags target and a recording HTTP proxy.

No internet access is used. Both servers bind 127.0.0.1 only.
"""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG_DIR = os.environ["PROBE_LOG_DIR"]
TARGET_LOG = os.path.join(LOG_DIR, "target.jsonl")
PROXY_LOG = os.path.join(LOG_DIR, "proxy.jsonl")

OLLAMA_TAGS = {
    "models": [
        {
            "name": "qwen2.5-coder:7b",
            "model": "qwen2.5-coder:7b",
            "modified_at": "2026-11-02T10:12:04.552131Z",
            "size": 4683087332,
            "digest": "dae161e27b0e90c8f1b6b0d1a1c4b4d1f2e3a4b5c6d7e8f9a0b1c2d3e4f5a6b7",
            "details": {
                "parent_model": "",
                "format": "gguf",
                "family": "qwen2",
                "families": ["qwen2"],
                "parameter_size": "7.6B",
                "quantization_level": "Q4_K_M",
            },
        }
    ]
}
OLLAMA_BODY = json.dumps(OLLAMA_TAGS).encode()
PROXY_BODY = b'{"models":[]}'
PROXY_502 = b"<html><body><h1>502 Bad Gateway</h1></body></html>"


def _append(path, record):
    record["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


class TargetHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        return

    def do_GET(self):
        _append(
            TARGET_LOG,
            {
                "path": self.path,
                "host": self.headers.get("Host"),
                "ua": self.headers.get("User-Agent"),
                "client": self.client_address[0],
            },
        )
        body = OLLAMA_BODY if self.path.rstrip("/") == "/api/tags" else b'{"error":"not found"}'
        self.send_response(200 if body is OLLAMA_BODY else 404)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Backend", "fake-ollama")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        self.wfile.write(body)


class ProxyHandler(BaseHTTPRequestHandler):
    """Recording proxy. Mode is read per request so the driver can flip 200/502."""

    protocol_version = "HTTP/1.1"
    mode = "ok"

    def log_message(self, *a):
        return

    def do_GET(self):
        _append(
            PROXY_LOG,
            {
                "mode": type(self).mode,
                "request_target": self.path,
                "host": self.headers.get("Host"),
                "ua": self.headers.get("User-Agent"),
                "absolute_form": self.path.startswith("http://"),
            },
        )
        if type(self).mode == "bad":
            body, code = PROXY_502, 502
            ctype = "text/html"
        else:
            body, code = PROXY_BODY, 200
            ctype = "application/json"
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Backend", "recording-proxy")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        self.wfile.write(body)


def start(target_port=18434, proxy_port=18899):
    servers = []
    for handler, port in ((TargetHandler, target_port), (ProxyHandler, proxy_port)):
        srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
    return servers
