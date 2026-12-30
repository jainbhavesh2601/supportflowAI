"""Test-only embedding server for deterministic worker-crash checks."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

calls = 0
lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        global calls
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with lock:
            calls += 1
            first = calls == 1
        if first:
            time.sleep(15)
        entries = [
            {"index": index, "embedding": [0.1] * 768} for index, _ in enumerate(payload["input"])
        ]
        data = json.dumps({"data": entries}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
