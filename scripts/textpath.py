"""Turn text into SVG <path> outlines (no fonts needed at render time).

Why: GitHub serves repo SVGs with `Content-Security-Policy: default-src 'none';
style-src 'unsafe-inline'; sandbox`, and Camo-proxied SVGs with
`default-src 'none'; img-src data:; style-src 'unsafe-inline'`. Neither allows
font-src, so @font-face (even base64) never loads. Outlined text always renders.

Shaping uses HarfBuzz (kerning, ligatures off by default, tabular numbers on
request). Variable fonts are pinned with `variations`, e.g. {"wght": 800, "opsz": 32}.

Usage (CLI, quick test):
    uv run scripts/textpath.py path/to/Font.ttf "luciotd." 96 --tracking -0.04 > out.svg
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import lru_cache

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont


@dataclass
class Outline:
    d: str          # SVG path data, already positioned
    width: float    # advance width in px (after tracking)
    ascent: float   # px above baseline
    descent: float  # px below baseline (positive number)


@lru_cache(maxsize=16)
def _load(font_path: str):
    blob = hb.Blob.from_file_path(font_path)
    face = hb.Face(blob)
    tt = TTFont(font_path)
    return face, tt


def text_to_path(
    font_path: str,
    text: str,
    size: float,
    *,
    x: float = 0.0,
    y: float = 0.0,               # baseline position
    tracking: float = 0.0,        # in em, e.g. -0.04 for display, +0.08 for mono labels
    variations: dict | None = None,
    features: dict | None = None, # e.g. {"tnum": True, "liga": False}
    precision: int = 2,
) -> Outline:
    face, tt = _load(font_path)
    font = hb.Font(face)
    if variations:
        font.set_variations(variations)
    upem = face.upem
    scale = size / upem

    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    feats = {"kern": True, "liga": False, "calt": True}
    feats.update(features or {})
    hb.shape(font, buf, feats)

    glyph_set = tt.getGlyphSet(location=variations) if variations else tt.getGlyphSet()
    order = tt.getGlyphOrder()
    fmt = lambda v: f"{round(v, precision):g}"

    parts: list[str] = []
    pen_x = 0.0
    track_units = tracking * upem
    infos, positions = buf.glyph_infos, buf.glyph_positions
    for i, (info, pos) in enumerate(zip(infos, positions)):
        name = order[info.codepoint]
        svg_pen = SVGPathPen(glyph_set, ntos=fmt)
        # font units -> px, flip Y (fonts are Y-up, SVG is Y-down)
        t = (scale, 0, 0, -scale, x + (pen_x + pos.x_offset) * scale, y - pos.y_offset * scale)
        glyph_set[name].draw(TransformPen(svg_pen, t))
        cmds = svg_pen.getCommands()
        if cmds:
            parts.append(cmds)
        pen_x += pos.x_advance
        if i < len(infos) - 1:
            pen_x += track_units

    hhea = tt["hhea"]
    return Outline(
        d="".join(parts),
        width=pen_x * scale,
        ascent=hhea.ascent * scale,
        descent=-hhea.descent * scale,
    )


def _main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("font")
    ap.add_argument("text")
    ap.add_argument("size", type=float)
    ap.add_argument("--tracking", type=float, default=0.0)
    ap.add_argument("--wght", type=float)
    ap.add_argument("--fill", default="#0B0B0C")
    a = ap.parse_args()
    var = {"wght": a.wght} if a.wght else None
    o = text_to_path(a.font, a.text, a.size, y=a.size, tracking=a.tracking, variations=var)
    w, h = o.width + 4, a.size + o.descent + 4
    print(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
        f'viewBox="0 0 {w:.0f} {h:.0f}" role="img" aria-label="{a.text}">'
        f'<title>{a.text}</title><path fill="{a.fill}" d="{o.d}"/></svg>'
    )


if __name__ == "__main__":
    _main()
