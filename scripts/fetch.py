"""Fetch every live number into data/cache/. Resilient by design.

- GitHub GraphQL: profile, contribution calendar and totals, public non-fork
  repos with languages, releases and release-asset downloads.
- Modrinth v2: projects of the Modrinth user and their versions.
- Appends one snapshot per UTC day to data/modrinth-history.json (the public
  API has no history, so we build our own).

If a source fails, its previous cache file is kept and data/cache/status.json
marks it stale; the build then labels the affected cards STALE. Exit code is 0
unless a source has never been fetched at all (nothing to fall back on).

Token: GITHUB_TOKEN or GH_TOKEN, else `gh auth token` (local runs).

    uv run scripts/fetch.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache"
HISTORY = ROOT / "data" / "modrinth-history.json"
PROFILE = yaml.safe_load((ROOT / "data" / "profile.yml").read_text(encoding="utf-8"))
LOGIN = PROFILE["identity"]["handle"]["value"]
MODRINTH_USER = PROFILE["links"]["modrinth"]["value"].rstrip("/").rsplit("/", 1)[-1]
UA = f"{LOGIN}/{LOGIN} profile build (github.com/{LOGIN}/{LOGIN})"
NOW = datetime.now(timezone.utc)

GQL = """
query($login: String!) {
  user(login: $login) {
    login createdAt
    contributionsCollection {
      totalCommitContributions totalPullRequestContributions totalIssueContributions
      totalPullRequestReviewContributions restrictedContributionsCount
      contributionCalendar { totalContributions
        weeks { contributionDays { date contributionCount contributionLevel weekday } } }
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes {
        name description url homepageUrl isArchived createdAt pushedAt stargazerCount forkCount
        primaryLanguage { name } licenseInfo { spdxId }
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } }
        releases(first: 20, orderBy: {field: CREATED_AT, direction: DESC}) {
          totalCount
          nodes { tagName name publishedAt isDraft isPrerelease url
                  releaseAssets(first: 50) { nodes { name downloadCount } } }
        }
      }
    }
  }
}
"""


def token() -> str:
    for k in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(k):
            return os.environ[k]
    if shutil.which("gh"):
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    raise RuntimeError("no GitHub token (set GITHUB_TOKEN or log in with gh)")


def fetch_github(client: httpx.Client) -> dict:
    r = client.post("https://api.github.com/graphql", json={"query": GQL, "variables": {"login": LOGIN}},
                    headers={"Authorization": f"bearer {token()}"})
    r.raise_for_status()
    body = r.json()
    if body.get("errors") or not (body.get("data") or {}).get("user"):
        raise RuntimeError(f"GraphQL error: {body.get('errors')}")
    user = body["data"]["user"]
    # Drop meta repos (this profile repo changes on every bot push; caching it would make
    # every run commit a new cache, forever).
    skip = set(PROFILE.get("languages_exclude_repos", [])) | set(PROFILE.get("log_exclude_repos", []))
    user["repositories"]["nodes"] = [r for r in user["repositories"]["nodes"] if r["name"] not in skip]
    if not user["contributionsCollection"]["contributionCalendar"]["weeks"]:
        raise RuntimeError("empty contribution calendar")
    return user


def fetch_modrinth(client: httpx.Client) -> list[dict]:
    r = client.get(f"https://api.modrinth.com/v2/user/{MODRINTH_USER}/projects")
    r.raise_for_status()
    projects = r.json()
    if not isinstance(projects, list):
        raise RuntimeError("unexpected Modrinth response")
    for p in projects:
        v = client.get(f"https://api.modrinth.com/v2/project/{p['id']}/version")
        v.raise_for_status()
        p["_versions"] = [
            {k: x.get(k) for k in ("version_number", "name", "date_published", "game_versions", "loaders", "downloads")}
            for x in v.json()
        ]
    keep = ("id", "slug", "title", "description", "downloads", "followers", "game_versions", "loaders",
            "published", "updated", "source_url", "_versions")
    # Stable order and only the fields the build uses: the API's order varies between calls.
    return sorted(({k: p.get(k) for k in keep} for p in projects), key=lambda p: p["slug"])


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def snapshot(projects: list[dict]) -> None:
    hist = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []
    day = NOW.date().isoformat()
    entry = {"date": day, "total": sum(p["downloads"] for p in projects),
             "followers": sum(p["followers"] for p in projects),
             "projects": {p["slug"]: p["downloads"] for p in projects}}
    hist = [h for h in hist if h["date"] != day] + [entry]
    write_json(HISTORY, sorted(hist, key=lambda h: h["date"]))


def main() -> int:
    status_path = CACHE / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    hard_fail = False
    with httpx.Client(timeout=30, headers={"User-Agent": UA}, follow_redirects=True) as client:
        for name, fn in (("github", fetch_github), ("modrinth", fetch_modrinth)):
            path = CACHE / f"{name}.json"
            try:
                result = fn(client)
                write_json(path, result)
                if name == "modrinth":
                    snapshot(result)
                status[name] = {"ok": True, "fetched_at": NOW.date().isoformat()}  # day only: no per-run churn
                print(f"fetch {name}: ok")
            except Exception as e:  # keep the last good cache, never crash the build for one source
                prev = status.get(name, {})
                status[name] = {"ok": False, "error": str(e)[:300],
                                "fetched_at": prev.get("fetched_at"), "failed_at": NOW.date().isoformat()}
                print(f"::warning::fetch {name} failed, keeping cache: {e}", file=sys.stderr)
                if not path.exists():
                    hard_fail = True
    write_json(status_path, status)
    return 1 if hard_fail else 0


if __name__ == "__main__":
    sys.exit(main())
