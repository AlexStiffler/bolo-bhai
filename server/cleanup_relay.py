"""Run behind an HTTPS reverse proxy. Configure credentials through host secrets."""

import hashlib
import hmac
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore, Lock
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from core.openai_protocol import ENDPOINT, read_edit, request_body
from core.writing import preserves_content

MAX_BYTES = 24_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        return None


class CleanupRelay(ThreadingHTTPServer):
    def __init__(self, address, upstream_key, token_hashes):
        super().__init__(address, CleanupHandler)
        self.upstream_key = upstream_key
        self.token_hashes = tuple(token_hashes)
        self.inflight = BoundedSemaphore(4)
        self.lock = Lock()
        self.last_request = {}

    def authorized_digest(self, header):
        prefix, _, token = header.partition(" ")
        if prefix != "Bearer" or not re.fullmatch(r"[A-Za-z0-9]{32,128}", token):
            return None
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        return next((item for item in self.token_hashes if hmac.compare_digest(item, digest)), None)

    def rate_limited(self, digest):
        with self.lock:
            now = monotonic()
            if now - self.last_request.get(digest, -2) < 2:
                return True
            self.last_request[digest] = now
            return False

    def proofread(self, text):
        request = Request(
            ENDPOINT,
            data=json.dumps(request_body(text)).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + self.upstream_key,
            },
        )
        with build_opener(NoRedirect()).open(request, timeout=5) as reply:
            return read_edit(reply.read(256_000))


class CleanupHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(8)
        super().setup()

    def log_message(self, *_):
        pass

    def respond(self, status, result=None):
        body = json.dumps(result or {}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def do_POST(self):
        if self.path != "/cleanup":
            self.respond(404)
            return
        digest = self.server.authorized_digest(self.headers.get("Authorization", ""))
        if digest is None:
            self.respond(401)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= MAX_BYTES:
                self.respond(413)
                return
            body = json.loads(self.rfile.read(length))
            text = body["text"]
            if not isinstance(text, str) or not text.strip() or set(body) != {"text"}:
                raise ValueError
        except (KeyError, OSError, ValueError, TypeError):
            self.respond(400)
            return
        if self.server.rate_limited(digest) or not self.server.inflight.acquire(blocking=False):
            self.respond(429)
            return
        try:
            edit = self.server.proofread(text)
            if not edit or not preserves_content(text, edit):
                self.respond(422)
                return
            self.respond(
                200,
                {
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [
                                {"type": "output_text", "text": json.dumps({"output": edit})}
                            ],
                        }
                    ],
                },
            )
        except (HTTPError, URLError, TimeoutError, OSError):
            self.respond(502)
        finally:
            self.server.inflight.release()


def main():
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key and os.name == "nt":
        from windows.credentials import get_key

        key = get_key()
    hashes = os.environ.get("FLOW_AI_RELAY_TOKEN_HASHES", "").split()
    if not key or not hashes or any(not re.fullmatch(r"[0-9a-f]{64}", item) for item in hashes):
        raise SystemExit("Set the upstream key and authorized token hashes through host secrets.")
    with CleanupRelay(("127.0.0.1", 8766), key, hashes) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
