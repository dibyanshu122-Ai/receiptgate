"""Local-only demo server. Never executes external actions."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json

from .gate import evaluate, baseline, default_policy
from .benchmark import run_benchmark

ROOT = Path(__file__).resolve().parents[1]
MAX_BODY = 100_000
EXAMPLES = [
    ("confirmed", "Sent email", "Matching terminal receipt + current read-back"),
    ("accepted_only", "Booking accepted", "Accepted for processing, not yet booked"),
    ("wrong_target", "Wrong application", "Confirmed receipt for a different application"),
    ("stale_state", "Stale document", "Read-back is older than the configured 5 min"),
    ("unknown", "No read-back", "Terminal receipt exists, but current state is unknown"),
    ("replay", "Receipt reused", "A receipt already belongs to another action"),
    ("reversed", "Booking reversed", "A previously booked state is no longer present"),
]


def load_examples():
    return [{"id": key, "title": title, "subtitle": subtitle,
             "snapshot": json.loads((ROOT / "examples" / (key + ".json")).read_text(encoding="utf-8"))}
            for key, title, subtitle in EXAMPLES]


class Handler(BaseHTTPRequestHandler):
    server_version = "ReceiptGate/0.1"

    def _reply(self, payload: bytes, content_type: str, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; frame-ancestors 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, obj, status=200):
        self._reply(json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                    "application/json; charset=utf-8", status)

    def do_GET(self):
        static = {"/": ("index.html", "text/html; charset=utf-8"),
                  "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                  "/style.css": ("style.css", "text/css; charset=utf-8")}
        if self.path in static:
            name, media = static[self.path]
            self._reply((ROOT / "receiptgate" / "web" / name).read_bytes(), media)
        elif self.path == "/api/examples":
            self._json({"examples": load_examples(), "policy": default_policy()})
        elif self.path == "/api/benchmark":
            results = run_benchmark()
            results.pop("cases")
            self._json(results)
        else:
            self._json({"error": "Not found"}, 404)

    def do_POST(self):
        if self.path != "/api/evaluate":
            self._json({"error": "Not found"}, 404)
            return
        if self.headers.get_content_type() != "application/json":
            self._json({"error": "Expected application/json"}, 415)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                self._json({"error": "Snapshot must contain 1–100000 bytes"}, 413)
                return
            snapshot = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeDecodeError):
            self._json({"error": "JSON is invalid"}, 400)
            return
        decision = evaluate(snapshot)
        self._json({"decision": decision.to_dict(),
                    "baselines": {kind: baseline(snapshot, kind) for kind in
                                  ("claim", "accepted", "confirmed", "lifecycle")}})


def serve(port=8765):
    if not 0 <= port <= 65535:
        raise ValueError("Port must be in range 0–65535")
    host = "127.0.0.1"
    with ThreadingHTTPServer((host, port), Handler) as httpd:
        print(f"ReceiptGate demo: http://{host}:{httpd.server_port} (Ctrl+C to stop)", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
