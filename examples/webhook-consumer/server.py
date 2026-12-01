"""Reference webhook consumer with ServerMind signature verification."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

SECRET = os.environ.get("SERVERMIND_WEBHOOK_SECRET", "change-me")


def verify(body: bytes, timestamp: str, signature: str) -> bool:
    expected = "sha256=" + hmac.new(
        SECRET.encode("utf-8"), f"{timestamp}.".encode("ascii") + body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature) and bool(timestamp)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        timestamp = self.headers.get("X-ServerMind-Timestamp", "")
        signature = self.headers.get("X-ServerMind-Signature", "")
        if not verify(body, timestamp, signature):
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b"invalid signature")
            return
        event = json.loads(body or b"{}")
        print(f"verified {event.get('event_type')} id={event.get('id')}")
        self.send_response(202)
        self.end_headers()
        self.wfile.write(b"accepted")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8099"))
    print(f"listening on http://127.0.0.1:{port}")
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
