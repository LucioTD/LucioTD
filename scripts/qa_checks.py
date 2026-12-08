"""Automated parts of docs/QA.md sections 2-4. Prints a Markdown report; exit 1 on failure.

    uv run scripts/qa_checks.py > qa/checks.md
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "assets" / "generated"
README = (ROOT / "README.md").read_text(encoding="utf-8")
KB = 1024
BUDGET = {"hero": 700 * KB, "card": 80 * KB, "signal": 150 * KB, "contrib": 150 * KB, "modrinth": 150 * KB,
          "languages": 150 * KB}
DEFAULT_BUDGET = 80 * KB
TOTAL_BUDGET = int(2.5 * 1024 * KB)

results: list[tuple[str, str, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, "PASS" if ok else "FAIL", detail))


def run(cmd: list[str]) -> tuple[int, str]:
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, (r.stdout + r.stderr).strip()


def main() -> int:
    # --- 2. asset checks
    rc, out = run([sys.executable, "scripts/lint_content.py"])
    check("lint_content (em dash, green, <script>, <text>, @font-face, data: outside hero, external refs)", rc == 0, out.splitlines()[-1])

    sizes = []
    for p in sorted(GEN.iterdir()):
        kind = p.name.split("-")[0].split(".")[0]
        budget = BUDGET.get(kind, DEFAULT_BUDGET)
        sizes.append((p.name, p.stat().st_size, budget))
    over = [s for s in sizes if s[1] > s[2]]
    check("per-asset budgets (hero 700 KB, cards 80 KB, stats/contrib 150 KB)", not over,
          ", ".join(f"{n} {s / KB:.0f} KB" for n, s, _ in over) or f"{len(sizes)} assets within budget")
    # payload as one viewer downloads it: one theme of each pair + hero
    light = [s for n, s, _ in sizes if not n.endswith(("-dark.svg", "-dark.png"))]
    total = sum(light)
    check("README payload <= 2.5 MB (one theme)", total <= TOTAL_BUDGET, f"{total / KB:.0f} KB")

    bad = []
    for p in GEN.glob("*.svg"):
        s = p.read_text(encoding="utf-8")
        if 'role="img"' not in s or "<title" not in s:
            bad.append(p.name)
    check('every SVG has role="img" and <title>', not bad, ", ".join(bad) or "all")

    imgs = re.findall(r"<img [^>]*>", README)
    no_alt = [i for i in imgs if not re.search(r'alt="[^"]{8,}"', i)]
    check("every README <img> has real alt text (>= 8 chars)", not no_alt, f"{len(imgs)} images" if not no_alt else str(no_alt[:2]))
    no_dims = [i for i in imgs if "width=" not in i]
    boxed = [i for i in re.findall(r"<picture>.*?</picture>", README, re.S) if 'height="' in i and "avatar" not in i]
    check("every README <img> has width; themed SVGs carry no fixed height (no mobile letterboxing)", not no_dims and not boxed,
          f"{len(no_dims)} without width, {len(boxed)} boxed" if (no_dims or boxed) else "all")

    # --- 3. design checks
    rc, out = run([sys.executable, "scripts/contrast.py"])
    check("contrast on light, dark, dimmed, dark high contrast", rc == 0, out.splitlines()[-1])
    frac = []
    for p in GEN.glob("*.svg"):
        s = p.read_text(encoding="utf-8")
        # 1 px strokes must sit on .5 coordinates. Look at horizontal/vertical hairline paths (stroke, no width override).
        for m in re.finditer(r'<path(?: class="[^"]*")?(?: pathLength="1")? stroke="#[0-9A-Fa-f]{6}" d="([^"]+)"', s):
            for y in re.findall(r"[MH](-?[\d.]+) (-?[\d.]+)", m.group(1)):
                pass
            for coord in re.findall(r"M[\d.]+ ([\d.]+)H", m.group(1)):
                if not coord.endswith(".5"):
                    frac.append(f"{p.name}: y={coord}")
            for coord in re.findall(r"M([\d.]+) [\d.]+V", m.group(1)):
                if not coord.endswith(".5"):
                    frac.append(f"{p.name}: x={coord}")
    check("1 px hairlines land on half pixels (crisp at 1x and 2x)", not frac, "; ".join(sorted(set(frac))[:8]))
    rendered = (ROOT / "qa" / "rendered.html").read_text(encoding="utf-8") if (ROOT / "qa" / "rendered.html").exists() else ""
    gaps = re.findall(r"</a>\s+<a [^>]*><themed-picture", rendered)
    check("side-by-side cards are back to back (no whitespace gap)", bool(rendered) and not gaps, f"{len(gaps)} gaps" if gaps else "none")

    # --- 4. content checks
    prof = yaml.safe_load((ROOT / "data" / "profile.yml").read_text(encoding="utf-8"))
    unconfirmed = []
    def walk(node, path=""):
        if isinstance(node, dict):
            if node.get("confirmed") is False and node.get("value"):
                v = str(node["value"])
                if v and v in README:
                    unconfirmed.append(f"{path}={v}")
            for k, v in node.items():
                walk(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")
    walk(prof)
    # Outlined SVG text is path data, so check README text plus every SVG <title>/<desc> (which carry the words).
    words = README + " ".join(" ".join(re.findall(r"<(?:title|desc)[^>]*>(.*?)</", p.read_text(encoding="utf-8"), re.S)) for p in GEN.glob("*.svg"))
    # The never-publish terms live in a local, gitignored file so the public repo doesn't list them.
    priv = ROOT / "data" / "never_publish.local.txt"
    terms = [l.strip() for l in priv.read_text(encoding="utf-8").splitlines() if l.strip()] if priv.exists() else []
    banned = [w for w in terms if w in words]
    check("only confirmed facts; never_publish items absent", not unconfirmed and not banned, ", ".join(unconfirmed + banned) or "clean")
    gh = json.loads((ROOT / "data" / "cache" / "github.json").read_text(encoding="utf-8"))
    mr = json.loads((ROOT / "data" / "cache" / "modrinth.json").read_text(encoding="utf-8"))
    total = sum(p["downloads"] for p in mr)
    cal = gh["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    check("numbers trace to cache (Modrinth total in README text)", f"{total:,}" in README, f"{total:,}")
    check("numbers trace to cache (contributions in contrib SVG)", f"{cal} contributions" in re.search(r"<title[^>]*>(.*?)</title>", (GEN / "contrib-light.svg").read_text(encoding="utf-8")).group(1), str(cal))
    rc, out = run([sys.executable, "scripts/health.py"])
    link_fail = [l for l in out.splitlines() if l.startswith("- ")]
    expected = [l for l in link_fail if "actions/workflows/build.yml" in l]
    check("links return < 400 (build-log link exempt until the workflow is pushed)", len(link_fail) == len(expected), "; ".join(link_fail) or "all ok")

    print("| Check | Result | Detail |\n|---|---|---|")
    for n, r, d in results:
        print(f"| {n} | **{r}** | {d} |")
    print("\n### Sizes\n\n| Asset | Size | Budget |\n|---|---:|---:|")
    for n, s, b in sorted(sizes, key=lambda x: -x[1]):
        print(f"| {n} | {s / KB:.1f} KB | {b / KB:.0f} KB |")
    print(f"| **payload, one theme** | **{total_kb(light)}** | 2560 KB |")
    return 1 if any(r == "FAIL" for _, r, _ in results) else 0


def total_kb(xs):
    return f"{sum(xs) / KB:.0f} KB"


if __name__ == "__main__":
    sys.exit(main())
