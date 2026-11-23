"""Serve site/ locally with caching turned off, so edits (and rebuilt data) show on a normal reload.

    python scripts/serve.py          # http://localhost:8000
    python scripts/serve.py 8001     # another port

Python's built-in `python -m http.server` lets the browser cache files, so after a rebuild the page can
keep showing old data until the cache is cleared.
"""

import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"


class NoCache(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"serving {SITE} at http://localhost:{port} (no caching; Ctrl+C to stop)")
    ThreadingHTTPServer(("", port), partial(NoCache, directory=SITE)).serve_forever()
