"""Honest preview: render README.md exactly as GitHub would, then screenshot it.

1. README.md -> GitHub's Markdown API (mode=gfm, context=<handle>/<handle>) -> qa/rendered.html
2. Wrap it in github-markdown-css (pinned copy in qa/vendor/) for light, dark and dark dimmed.
3. Serve the repo with scripts/serve_like_github.py (GitHub's image CSP headers).
4. Screenshot with Playwright: engines x column widths x themes x motion.
   Reduced motion uses real browser preferences (Playwright's emulation does not
   reach SVGs inside <img>; see docs/RESEARCH.md section 2). WebKit has no
   switch for it, so WebKit runs with motion only.

    uv run scripts/qa_render.py            # full matrix into qa/shots/
    uv run scripts/qa_render.py --quick    # chromium, 846 px, light + dark
"""
from __future__ import annotations

import argparse
import io
import subprocess
import sys
import time
from pathlib import Path

import yaml
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "qa"
SHOTS = QA / "shots"
PORT = 8765
HANDLE = yaml.safe_load((ROOT / "data" / "profile.yml").read_text(encoding="utf-8"))["identity"]["handle"]["value"]
THEMES = {  # css file, canvas, color scheme
    "light": ("github-markdown-light.css", "#ffffff", "light"),
    "dark": ("github-markdown-dark.css", "#0d1117", "dark"),
    "dimmed": ("github-markdown-dark.css", "#212830", "dark"),
}
WIDTHS = {"375": (375, 343), "846": (1280, 846), "1012": (1440, 1012)}  # viewport, column


def render_markdown() -> str:
    r = subprocess.run(["gh", "api", "markdown", "-f", "mode=gfm", "-f", f"context={HANDLE}/{HANDLE}",
                        "-F", "text=@README.md"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(f"markdown API failed: {r.stderr}")
    (QA / "rendered.html").write_text(r.stdout, encoding="utf-8")
    return r.stdout


def page(html: str, theme: str, col: int) -> Path:
    css, bg, _ = THEMES[theme]
    extra = ".markdown-body{background:#212830;color:#d1d7e0}" if theme == "dimmed" else ""
    p = QA / f"_preview-{theme}-{col}.html"
    p.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><base href="/">
<meta name="viewport" content="width=device-width">
<link rel="stylesheet" href="/qa/vendor/{css}"><style>body{{margin:0;background:{bg}}}
.markdown-body{{box-sizing:border-box;width:{col}px;margin:24px auto;padding:0;{''}}}{extra}</style></head>
<body><article class="markdown-body">{html}</article></body></html>""", encoding="utf-8")
    return p


def launch(pw, engine: str, reduced: bool):
    if engine == "chromium":
        return pw.chromium.launch(args=["--force-prefers-reduced-motion"] if reduced else [])
    if engine == "firefox":
        return pw.firefox.launch(firefox_user_prefs={"ui.prefersReducedMotion": 1 if reduced else 0})
    return pw.webkit.launch()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--widths", default="", help="comma list, e.g. 375,846")
    a = ap.parse_args()
    SHOTS.mkdir(parents=True, exist_ok=True)
    html = render_markdown()
    srv = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "serve_like_github.py"), "--port", str(PORT)],
                           cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    engines = ["chromium"] if a.quick else ["chromium", "firefox", "webkit"]
    widths = {k: WIDTHS[k] for k in a.widths.split(",")} if a.widths else ({"846": WIDTHS["846"]} if a.quick else WIDTHS)
    themes = ["light", "dark"] if a.quick else list(THEMES)
    motions = [False] if a.quick else [False, True]
    try:
        with sync_playwright() as pw:
            for eng in engines:
                for reduced in motions:
                    if reduced and eng == "webkit":
                        continue
                    b = launch(pw, eng, reduced)
                    for th in themes:
                        for wk, (vw, col) in widths.items():
                            p = page(html, th, col)
                            ctx = b.new_context(viewport={"width": vw, "height": 900}, color_scheme=THEMES[th][2],
                                                device_scale_factor=1)
                            pg = ctx.new_page()
                            pg.goto(f"http://127.0.0.1:{PORT}/qa/{p.name}")
                            pg.wait_for_load_state("networkidle")
                            # Browsers pause SVG animations in off-screen images. Make the viewport as tall
                            # as the page so every image is "on screen", then let all animations finish.
                            pg.set_viewport_size({"width": vw, "height": pg.evaluate("document.documentElement.scrollHeight")})
                            pg.wait_for_timeout(3500)
                            name = f"{eng}_{th}_{wk}_{'reduced' if reduced else 'motion'}.png"
                            pg.screenshot(path=str(SHOTS / name), full_page=True)
                            ctx.close()
                            print(name)
                    b.close()
            if not a.quick:
                frames(pw)
    finally:
        srv.terminate()
        for f in QA.glob("_preview-*.html"):
            f.unlink()


def frames(pw) -> None:
    """Animated SVGs at 0, 0.6, 1.2, 3 s (seeked, not timed) + a hero GIF."""
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 846, "height": 428}, device_scale_factor=1)
    gen = ROOT / "assets" / "generated"
    for name, h in (("hero.svg", 428), ("contrib-light.svg", 192), ("modrinth-light.svg", 204), ("focus-light.svg", 32)):
        pg.set_viewport_size({"width": 846, "height": h})
        pg.goto((gen / name).as_uri())
        pg.wait_for_timeout(200)
        for t in (0, 0.6, 1.2, 3.0):
            pg.evaluate("t => document.getAnimations().forEach(a => { a.pause(); a.currentTime = t * 1000; })", t)
            pg.screenshot(path=str(SHOTS / f"frame_{name[:-4]}_{t:.1f}s.png"), animations="allow", timeout=10000)
    pg.set_viewport_size({"width": 846, "height": 428})
    pg.goto((gen / "hero.svg").as_uri())
    pg.wait_for_timeout(200)
    imgs, t = [], 0.0
    while t <= 3.0:
        pg.evaluate("t => document.getAnimations().forEach(a => { a.pause(); a.currentTime = t * 1000; })", t)
        imgs.append(Image.open(io.BytesIO(pg.screenshot(animations="allow", timeout=10000))).convert("RGB")
                    .quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
        t += 0.08
    durs = [80] * (len(imgs) - 1) + [1500]
    imgs[0].save(QA / "hero.gif", save_all=True, append_images=imgs[1:], duration=durs, loop=0, optimize=True)
    b.close()


if __name__ == "__main__":
    main()
