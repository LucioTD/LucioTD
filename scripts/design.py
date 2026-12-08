"""Shared design primitives: tokens, outlined type, motifs, SVG wrapper.

Every visual in assets/generated is drawn from these helpers so the whole
profile stays on one system. Change a colour in design/tokens.json and every
asset follows on the next build.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import barcode

from textpath import text_to_path

ROOT = Path(__file__).resolve().parents[1]
TOK = json.loads((ROOT / "design" / "tokens.json").read_text(encoding="utf-8"))
W = TOK["layout"]["canvas"]
EASE = TOK["motion"]["ease_enter"]
PAPER = TOK["paper"]
INK = TOK["neutral"]["950"]
PAPER_MUTED = TOK["neutral"]["600"]
PAPER_HAIR = TOK["neutral"]["300"]
THEMES = ("light", "dark")


@dataclass(frozen=True)
class Face:
    file: str
    variations: dict | None = None

    @property
    def path(self) -> str:
        return str(ROOT / "fonts" / self.file)


DISPLAY = Face("InterDisplay-ExtraBold.ttf")
MONO = Face("GeistMono[wght].ttf", {"wght": 500})


def theme(name: str) -> dict:
    return TOK["theme"][name]


# ------------------------------------------------------------------ type
def measure(face: Face, text: str, size: float, tracking: float = 0.0, tnum: bool = False) -> float:
    feats = {"tnum": True} if tnum else None
    return text_to_path(face.path, text, size, tracking=tracking, variations=face.variations, features=feats).width


def text(face: Face, s: str, size: float, x: float, y: float, *, fill: str, tracking: float = 0.0,
         anchor: str = "start", tnum: bool = False, cls: str = "", maxw: float | None = None,
         attrs: str = "") -> tuple[str, float]:
    """Outlined text as one <path>. Shrinks to fit maxw. Returns (svg, width)."""
    feats = {"tnum": True} if tnum else None
    w = measure(face, s, size, tracking, tnum)
    if maxw and w > maxw:
        size *= maxw / w
        w = measure(face, s, size, tracking, tnum)
    dx = {"start": x, "end": x - w, "middle": x - w / 2}[anchor]
    o = text_to_path(face.path, s, size, x=dx, y=y, tracking=tracking, variations=face.variations, features=feats)
    c = f' class="{cls}"' if cls else ""
    return f'<path{c}{attrs} fill="{fill}" d="{o.d}"/>', w


def label(s: str, x: float, y: float, fill: str, *, size: float = 10, **kw) -> tuple[str, float]:
    """Mono caps label, +0.08 em tracking."""
    return text(MONO, s.upper(), size, x, y, fill=fill, tracking=0.08, **kw)


def data(s: str, x: float, y: float, fill: str, *, size: float = 13, **kw) -> tuple[str, float]:
    """Mono data text with tabular figures."""
    return text(MONO, s, size, x, y, fill=fill, tnum=True, **kw)


def wrap(face: Face, s: str, size: float, maxw: float, max_lines: int) -> list[str]:
    words, lines, cur = s.split(), [], ""
    for wd in words:
        trial = f"{cur} {wd}".strip()
        if measure(face, trial, size) <= maxw:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and measure(face, last + "...", size) > maxw:
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        lines[-1] = last.rstrip(",;:") + "..."
    return lines


# ------------------------------------------------------------------ motifs
def code128(s: str, x: float, y: float, h: float, module: float, fill: str, cls: str = "") -> tuple[str, float]:
    """A real Code 128 barcode of s (python-barcode), as one path."""
    bits = barcode.get("code128", s).build()[0]
    d, i = [], 0
    while i < len(bits):
        if bits[i] == "1":
            j = i
            while j < len(bits) and bits[j] == "1":
                j += 1
            d.append(f"M{x + i * module:g} {y:g}h{(j - i) * module:g}v{h:g}h{-(j - i) * module:g}z")
            i = j
        else:
            i += 1
    c = f' class="{cls}"' if cls else ""
    return f'<path{c} fill="{fill}" d="{"".join(d)}"/>', len(bits) * module


def crop_marks(x: float, y: float, w: float, h: float, stroke: str, *, off: float = 6, arm: float = 8, cls: str = "crop") -> str:
    p = []
    for cx, cy, sx, sy in [(x, y, -1, -1), (x + w, y, 1, -1), (x, y + h, -1, 1), (x + w, y + h, 1, 1)]:
        ox, oy = cx + sx * off, cy + sy * off
        p.append(f"M{ox:g} {oy - sy * arm:g}V{oy:g}H{ox - sx * arm:g}")
    return f'<path class="{cls}" fill="none" stroke="{stroke}" stroke-width="1" d="{"".join(p)}"/>'


def reticle(cx: float, cy: float, color: str, *, gap: float = 4, arm: float = 14, box: float = 10,
            bracket: float = 4, cls: str = "ret") -> str:
    """The pfp crosshair, reduced to a thin cross with a centre gap and corner brackets."""
    d = (f"M{cx - gap - arm:g} {cy:g}H{cx - gap:g}M{cx + gap:g} {cy:g}H{cx + gap + arm:g}"
         f"M{cx:g} {cy - gap - arm:g}V{cy - gap:g}M{cx:g} {cy + gap:g}V{cy + gap + arm:g}")
    b = []
    for sx, sy in [(-1, -1), (1, -1), (-1, 1), (1, 1)]:
        px, py = cx + sx * box, cy + sy * box
        b.append(f"M{px:g} {py - sy * bracket:g}V{py:g}H{px - sx * bracket:g}")
    return (f'<g class="{cls}"><path fill="none" stroke="{color}" stroke-width="1.25" d="{d}"/>'
            f'<path fill="none" stroke="{color}" stroke-width="1" d="{"".join(b)}"/></g>')


def glitch_bar(x: float, y: float, fill: str) -> str:
    """3-5 offset blocks, echoing the banner's glitch bars. Fixed geometry, not random."""
    blocks = [(0, 0, 56, 3), (60, 0, 12, 3), (76, 0, 4, 3), (8, 5, 24, 2), (36, 5, 40, 2)]
    return "".join(f'<rect x="{x + bx:g}" y="{y + by:g}" width="{bw}" height="{bh}" fill="{fill}"/>' for bx, by, bw, bh in blocks)


def dot_grid(pid: str, color: str, opacity: float = 0.16) -> str:
    return (f'<pattern id="{pid}" width="16" height="16" patternUnits="userSpaceOnUse">'
            f'<circle cx="8" cy="8" r=".8" fill="{color}" fill-opacity="{opacity}"/></pattern>')


# ------------------------------------------------------------------ svg + motion
def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def svg(w: float, h: float, title: str, body: str, *, css: str = "", desc: str = "") -> str:
    style = f"<style>{css}</style>" if css else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{w:g}" height="{h:g}" viewBox="0 0 {w:g} {h:g}" role="img" aria-labelledby="t d">'
            f'<title id="t">{esc(title)}</title><desc id="d">{esc(desc or title)}</desc>{style}{body}</svg>\n')


def motion(rules: str) -> str:
    """All motion sits inside the no-preference query. Unanimated state = final frame."""
    return "@media (prefers-reduced-motion: no-preference){" + " ".join(rules.split()) + "}"


KEYFRAMES = """
@keyframes draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
@keyframes fade{from{opacity:0}to{opacity:1}}
@keyframes wipe{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}}
"""
