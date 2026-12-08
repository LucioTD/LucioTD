"""Fail the build on rule violations. Exit code 1 if anything is found.

Checks every text file we author or generate:
  - em dash (U+2014) anywhere
  - green-ish hex colors (hue 80-170 deg, saturation > 25%)
  - in SVGs under assets/generated: <script>, @font-face, <text> elements,
    external href/src, and data: URIs (allowed only in assets/generated/hero*.svg,
    the rule 7 exception approved 2026-12-08)

    uv run scripts/lint_content.py
"""
from __future__ import annotations

import colorsys
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT_EXT = {".md", ".svg", ".yml", ".yaml", ".json", ".py", ".j2", ".html", ".txt", ".toml"}
SKIP_DIRS = {".git", ".venv", "node_modules", "fonts", "qa", "__pycache__"}
SKIP_FILES = {"lint_content.py"}  # this file names the rules it checks

HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
EM_DASH = chr(0x2014)


def is_green(h: str) -> bool:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return 80 <= hue * 360 <= 170 and sat > 0.25 and 0.1 < light < 0.95


def main() -> int:
    problems: list[str] = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in TEXT_EXT or p.name in SKIP_FILES:
            continue
        if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        rel = p.relative_to(ROOT).as_posix()
        text = p.read_text(encoding="utf-8", errors="replace")

        for n, line in enumerate(text.splitlines(), 1):
            if EM_DASH in line:
                problems.append(f"{rel}:{n}: em dash")
            for m in HEX.finditer(line):
                if is_green(m.group(0)):
                    problems.append(f"{rel}:{n}: green-ish color {m.group(0)}")

        if p.suffix == ".svg" and rel.startswith("assets/generated/"):
            low = text.lower()
            data_ok = Path(rel).name.startswith("hero")
            if "<script" in low:
                problems.append(f"{rel}: <script>")
            if "@font-face" in low:
                problems.append(f"{rel}: @font-face (fonts never load on GitHub; outline text)")
            if re.search(r"<text[\s>]", low):
                problems.append(f"{rel}: <text> element (outline it with scripts/textpath.py)")
            if re.search(r"(href|src)\s*=\s*[\"']https?://", low):
                problems.append(f"{rel}: external reference (blocked inside <img> SVGs)")
            if "data:" in low and not data_ok:
                problems.append(f"{rel}: data: URI outside the hero (CLAUDE.md rule 7)")

    for line in problems:
        print(line)
    print(f"\n{len(problems)} problem(s)" if problems else "lint_content: clean")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
