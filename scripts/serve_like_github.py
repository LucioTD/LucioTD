"""Local static server that reproduces GitHub's image CSP headers.

Paths under /external/ get Camo's policy (data: images allowed, fonts blocked).
Everything else gets the raw.githubusercontent.com policy (data: and fonts blocked).
Point Playwright at http://localhost:8765/qa/preview.html to see what GitHub
would really render.

    uv run scripts/serve_like_github.py [--port 8765]
"""
from __future__ import annotations

import argparse
import http.server
import socketserver
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
CAMO_CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".svg": "image/svg+xml", ".webp": "image/webp"}

    def end_headers(self) -> None:
        path = self.path.split("?", 1)[0]
        if path.endswith((".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif")):
            self.send_header("Content-Security-Policy", CAMO_CSP if path.startswith("/external/") or "/external/" in path else RAW_CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    handler = partial(Handler, directory=str(ROOT))
    with socketserver.ThreadingTCPServer(("127.0.0.1", a.port), handler) as srv:
        print(f"serving {ROOT} with GitHub CSP on http://127.0.0.1:{a.port}")
        srv.serve_forever()


if __name__ == "__main__":
    main()
