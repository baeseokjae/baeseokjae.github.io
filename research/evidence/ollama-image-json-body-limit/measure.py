#!/usr/bin/env python3
"""Measure a toy inclusive body cap over loopback; CSV goes to stdout."""

import csv
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from itertools import product
import sys
from threading import Thread

from budget import body_from_bytes, byte_budget

MODEL = "gemma4"
PROMPTS = {"ascii": "Read A.", "utf8": "Read 猫."}  # Same Unicode code-point count.
LENGTHS = (96, 97, 98)
PATH = "/api/chat"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def read_body(self):
        if (self.path != PATH or self.headers.get_content_type() != "application/json"
                or self.headers.get("Content-Encoding") is not None
                or self.headers.get("Transfer-Encoding") is not None):
            raise ValueError("unexpected fixture path, media type or encoding")
        declared = int(self.headers["Content-Length"])
        body = self.rfile.read(declared)
        if len(body) != declared:
            raise IOError("incomplete fixture body")
        return body

    def reply(self, status):
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()


class Upstream(Handler):
    def do_POST(self):
        self.server.received.append(self.read_body())
        self.reply(204)


class Gateway(Handler):
    def do_POST(self):
        body = self.read_body()
        self.server.received.append(body)
        cap = self.server.cap
        if cap is not None and len(body) > cap:
            self.reply(413)
            return
        self.reply(send(self.server.upstream_port, body))


@contextmanager
def loopback(handler):
    with HTTPServer(("127.0.0.1", 0), handler) as server:
        server.received = []
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def send(port, body):
    client = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        client.request("POST", PATH, body=body, headers={"Content-Type": "application/json",
                                                        "Content-Length": str(len(body))})
        response = client.getresponse()
        response.read()
        return response.status
    finally:
        client.close()


def run():
    with loopback(Upstream) as upstream, loopback(Gateway) as gateway:
        gateway.upstream_port = upstream.server_port
        for label, count, n in product(PROMPTS, (1, 2), LENGTHS):
            prompt = PROMPTS[label]
            lengths = [n] * count
            images = [bytes((i + j) % 256 for i in range(n)) for j in range(count)]
            body = body_from_bytes(MODEL, prompt, images)
            predicted = byte_budget(MODEL, prompt, lengths, None)["predicted_body_bytes"]
            caps = (("body_minus_1", predicted - 1), ("body_exact", predicted),
                    ("body_plus_1", predicted + 1), ("uncapped", None),
                    ("fixed_230", 230), ("fixed_300", 300))
            for name, cap in caps:
                gateway.cap = cap
                gateway.received.clear()
                upstream.received.clear()
                status = send(gateway.server_port, body)
                plan = byte_budget(MODEL, prompt, lengths, cap)
                expected = 204 if plan["fits"] else 413
                if status != expected or gateway.received != [body] or len(body) != predicted:
                    raise AssertionError((label, count, n, name, status, expected))
                if upstream.received != ([body] if plan["fits"] else []):
                    raise AssertionError("upstream reach or forwarded bytes differed")
                yield {"prompt": label, "prompt_utf8_bytes": len(prompt.encode("utf-8")),
                       "image_count": count, "each_raw_bytes": n, "case": name, **plan,
                       "serialized_body_bytes": len(body),
                       "gateway_received_bytes": len(gateway.received[0]), "http_status": status,
                       "upstream_reached": bool(upstream.received),
                       "upstream_received_bytes": len(upstream.received[0]) if upstream.received else None}


def main():
    rows = list(run())
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
