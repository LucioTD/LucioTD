"""Weekly health check (run by .github/workflows/health.yml, also fine locally).

Fails (exit 1) and writes a Markdown report when:
  - an image in README.md is missing from the repo, or its live raw URL is not
    200 with an image content type (checked only in CI, where the push exists)
  - an http(s) link in README.md does not answer below 400
  - a data source has not been fetched successfully for more than 48 hours

    uv run scripts/health.py [--out health.md] [--offline]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--offline", action="store_true", help="skip network checks")
    a = ap.parse_args()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    problems: list[str] = []

    srcs = sorted(set(re.findall(r'(?:src|srcset)="([^"]+)"', readme)))
    repo = os.environ.get("GITHUB_REPOSITORY")
    with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": "profile-health-check"}) as c:
        for s in srcs:
            if s.startswith("http"):
                continue
            if not (ROOT / s).exists():
                problems.append(f"missing file `{s}`")
            elif repo and not a.offline:
                r = c.get(f"https://raw.githubusercontent.com/{repo}/HEAD/{s}")
                if r.status_code != 200 or not (s.endswith((".svg", ".png")) and r.headers.get("content-type", "").startswith(("image/", "text/plain"))):
                    problems.append(f"`{s}` live: {r.status_code} {r.headers.get('content-type')}")
        if not a.offline:
            for url in sorted(set(re.findall(r'href="(https?://[^"]+)"|\]\((https?://[^)]+)\)', readme))):
                u = url[0] or url[1]
                try:
                    r = c.get(u)
                    if r.status_code >= 400:
                        problems.append(f"link {u}: {r.status_code}")
                except httpx.HTTPError as e:
                    problems.append(f"link {u}: {type(e).__name__}")

    status = json.loads((ROOT / "data" / "cache" / "status.json").read_text(encoding="utf-8"))
    for name, st in status.items():
        last = st.get("fetched_at")
        if not last or date.fromisoformat(last[:10]) < date.today() - timedelta(days=2):
            problems.append(f"data source `{name}` last fetched {last or 'never'}: {st.get('error', '')}")

    report = "\n".join(["## Profile health check", ""] + [f"- {p}" for p in problems]) if problems else "Profile health: all good."
    print(report)
    if a.out:
        Path(a.out).write_text(report + "\n", encoding="utf-8")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
