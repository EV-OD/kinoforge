"""Serve the live preview on this computer only, and keep the reviewer's notes in data/<film>/review.json.

    python3 prototypes/live_preview/serve.py [port]
"""
import json
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 4790
OWN = {f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"}


class Page(SimpleHTTPRequestHandler):
    def __init__(self, *a):
        super().__init__(*a, directory=str(HERE))

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *a):
        pass

    def do_POST(self):
        m = re.fullmatch(r"/data/([\w-]+)/review\.json", self.path)
        n = int(self.headers.get("Content-Length") or 0)
        if not m or self.headers.get("Origin") not in OWN or n > 1_000_000 or not (HERE / "data" / m[1]).is_dir():
            return self.send_error(403)
        try:
            notes = json.loads(self.rfile.read(n))
        except ValueError:
            return self.send_error(400)
        (HERE / "data" / m[1] / "review.json").write_text(json.dumps(notes, indent=1))
        self.send_response(204)
        self.end_headers()


ThreadingHTTPServer(("127.0.0.1", PORT), Page).serve_forever()
