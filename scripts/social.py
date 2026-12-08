"""Tier 2: repo social previews (#17) and repo README headers (#18).

For every featured project that has a GitHub repo:
  assets/social/<repo>.png              1280x640, under 1 MB. Upload by hand in the repo's
                                         Settings > Social preview (there is no API for it).
  assets/repo-headers/<repo>-light.svg  846 px header block for the repo's own README,
  assets/repo-headers/<repo>-dark.svg   plus <repo>.md with the <picture> snippet to paste.

Nothing is pushed to those repos; PRs only after Lucio says yes.

    uv run scripts/fetch.py && uv run scripts/social.py
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

import design as D
from design import INK, PAPER, PAPER_MUTED, TOK, label, data, text, svg

ROOT = D.ROOT
SOCIAL = ROOT / "assets" / "social"
HEADERS = ROOT / "assets" / "repo-headers"


def meta(repo: dict) -> list[tuple[str, str]]:
    rel = next((r for r in repo["releases"]["nodes"] if not r["isDraft"]), None)
    m = []
    if repo.get("primaryLanguage"):
        m.append(("Language", repo["primaryLanguage"]["name"]))
    if rel:
        m.append(("Release", rel["tagName"]))
    if repo.get("licenseInfo"):
        m.append(("License", repo["licenseInfo"]["spdxId"]))
    return m


def social_svg(handle: str, repo: dict) -> str:
    Wd, H = 1280, 640
    sig = TOK["signal"]["light"]
    b = [f'<rect width="{Wd}" height="{H}" fill="{PAPER}"/>',
         f'<defs>{D.dot_grid("g", INK, .14)}</defs><rect x="48" y="48" width="{Wd - 96}" height="{H - 96}" fill="url(#g)"/>',
         f'<rect x="40.5" y="40.5" width="{Wd - 81}" height="{H - 81}" fill="none" stroke="{INK}" stroke-width="1.5"/>',
         D.crop_marks(40, 40, Wd - 80, H - 80, INK, off=10, arm=14)]
    b.append(label(f"{handle} / {repo['name']}", 88, 110, PAPER_MUTED, size=18)[0])
    b.append(label("github.com", Wd - 88, 110, PAPER_MUTED, size=18, anchor="end")[0])
    b.append(f'<path stroke="{INK}" stroke-width="1.5" d="M88 132H{Wd - 88}"/>')
    b.append(text(D.DISPLAY, repo["name"], 132, 82, 290, fill=INK, tracking=-0.04, maxw=Wd - 176)[0])
    for i, ln in enumerate(D.wrap(D.MONO, repo.get("description") or "", 26, Wd - 176, 3)):
        b.append(data(ln, 88, 360 + i * 38, INK, size=26)[0])
    b.append(f'<path stroke="{TOK["neutral"]["300"]}" stroke-width="1.5" d="M88 478H{Wd - 88}"/>')
    for i, (k, v) in enumerate(meta(repo)):
        x = 88 + i * 250
        b.append(label(k, x, 516, PAPER_MUTED, size=16)[0])
        b.append(data(v, x, 552, INK, size=24, maxw=230)[0])
    bc, bw = D.code128(repo["name"], 0, 0, 0, 1, INK)
    mod = min(2.0, 260 / bw)
    b.append(D.code128(repo["name"], Wd - 88 - bw * mod, 504, 52, mod, INK)[0])
    b.append(D.reticle(Wd - 120, 210, sig, gap=6, arm=22, box=16, bracket=6))
    return svg(Wd, H, f"{repo['name']} social preview", "".join(b))


def header_svg(handle: str, repo: dict, th: str) -> str:
    t = D.theme(th)
    H = 156
    b = [label(f"{handle} / {repo['name']}", 0, 18, t["muted"])[0],
         f'<path stroke="{t["hairline"]}" d="M0 30.5H{D.W}"/>',
         text(D.DISPLAY, repo["name"], 44, -1, 82, fill=t["text"], tracking=-0.03, maxw=D.W - 140)[0]]
    bc, bw = D.code128(repo["name"], 0, 0, 0, 1, t["text"])
    mod = min(1.0, 120 / bw)
    b.append(D.code128(repo["name"], D.W - bw * mod, 52, 26, mod, t["text"])[0])
    for i, ln in enumerate(D.wrap(D.MONO, repo.get("description") or "", 13, D.W, 1)):
        b.append(data(ln, 0, 108, t["muted"])[0])
    b.append(f'<path stroke="{t["hairline"]}" d="M0 124.5H{D.W}"/>')
    x = 0.0
    for k, v in meta(repo):
        p, w1 = label(k, x, 146, t["muted"])
        q, w2 = data(v, x + w1 + 10, 146, t["text"])
        b += [p, q]
        x += w1 + w2 + 36
    return svg(D.W, H, f"{repo['name']}: {repo.get('description') or ''}", "".join(b))


def main() -> None:
    prof = yaml.safe_load((ROOT / "data" / "profile.yml").read_text(encoding="utf-8"))
    handle = prof["identity"]["handle"]["value"]
    gh = json.loads((ROOT / "data" / "cache" / "github.json").read_text(encoding="utf-8"))
    repos = {r["name"]: r for r in gh["repositories"]["nodes"]}
    targets = [repos[f["repo"]] for f in prof["projects_shortlist"]["featured"] if f.get("repo") in repos]
    SOCIAL.mkdir(parents=True, exist_ok=True)
    HEADERS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 640}, device_scale_factor=1)
        for r in targets:
            src = SOCIAL / f"_{r['name']}.svg"
            src.write_text(social_svg(handle, r), encoding="utf-8")
            pg.goto(src.as_uri())
            out = SOCIAL / f"{r['name']}.png"
            pg.screenshot(path=str(out))
            src.unlink()
            for th in D.THEMES:
                (HEADERS / f"{r['name']}-{th}.svg").write_text(header_svg(handle, r, th), encoding="utf-8")
            raw = f"https://raw.githubusercontent.com/{handle}/{handle}/main/assets/repo-headers/{r['name']}"
            (HEADERS / f"{r['name']}.md").write_text(
                f'<picture><source media="(prefers-color-scheme: dark)" srcset="{raw}-dark.svg">'
                f'<img src="{raw}-light.svg" width="846" alt="{D.esc(r["name"])}: {D.esc(r.get("description") or "")}"></picture>\n',
                encoding="utf-8")
            print(f"{out.name:28} {out.stat().st_size / 1024:6.0f} KB")
        b.close()


if __name__ == "__main__":
    main()
