"""WCAG 2.1 contrast check of every token pair the profile actually uses.

Text needs 4.5:1, large text and UI/graphic marks 3:1. Canvases are GitHub's
(Primer 11.10.1, verified 2026-12-08): light, dark, dark dimmed, dark high contrast.
The hero is a paper sheet in every theme, so its pairs are checked on paper.
Hairlines and the contribution ramp's empty cell are decorative and only reported.

    uv run scripts/contrast.py      # exit 1 on any failure
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOK = json.loads((ROOT / "design" / "tokens.json").read_text(encoding="utf-8"))
CANVAS = {"light": {"light": "#ffffff"}, "dark": {"dark": "#0d1117", "dimmed": "#212830", "dark-hc": "#010409"}}


def lum(h: str) -> float:
    h = h.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def ratio(a: str, b: str) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def main() -> int:
    rows, fails = [], 0
    for th, canvases in CANVAS.items():
        t = TOK["theme"][th]
        checks = [("text", t["text"], 4.5), ("muted", t["muted"], 4.5), ("accent", t["accent"], 4.5),
                  ("signal (peak label)", t["signal"], 4.5), ("accent_graphic (bars)", t["accent_graphic"], 3.0)]
        checks += [(f"contrib ramp {i}", c, 3.0) for i, c in enumerate(t["contrib_ramp"]) if i >= 2]
        for cname, bg in canvases.items():
            for name, fg, need in checks:
                r = ratio(fg, bg)
                ok = r >= need
                fails += not ok
                rows.append((th, cname, name, fg, bg, r, need, "ok" if ok else "FAIL"))
            for name, fg in (("hairline", t["hairline"]), ("contrib ramp 0", t["contrib_ramp"][0]), ("contrib ramp 1", t["contrib_ramp"][1])):
                rows.append((th, cname, name, fg, bg, ratio(fg, bg), 0, "info"))
    paper, ink = TOK["paper"], TOK["neutral"]["950"]
    for name, fg, need in (("hero ink", ink, 4.5), ("hero muted", TOK["neutral"]["600"], 4.5), ("hero signal", TOK["signal"]["light"], 3.0)):
        r = ratio(fg, paper)
        fails += r < need
        rows.append(("hero", "paper", name, fg, paper, r, need, "ok" if r >= need else "FAIL"))
    print(f"{'theme':6} {'canvas':8} {'pair':24} {'fg':8} {'bg':8} {'ratio':>6} {'need':>5}  result")
    for r in rows:
        print(f"{r[0]:6} {r[1]:8} {r[2]:24} {r[3]:8} {r[4]:8} {r[5]:6.2f} {r[6]:5.1f}  {r[7]}")
    print(f"\n{fails} failure(s)" if fails else "\ncontrast: all pairs pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
