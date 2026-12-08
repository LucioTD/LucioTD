"""Build the profile: design/tokens.json + data/* -> assets/generated/* + README.md.

Reads only cached data (run scripts/fetch.py first). Every number on the page
comes from data/cache/*.json or data/modrinth-history.json.

No churn: if nothing but the build stamp would change, nothing is written, so
the workflow commits only when the profile actually changed.

    uv run scripts/build.py [--force]
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from PIL import Image, ImageDraw

import design as D
from design import INK, PAPER, PAPER_HAIR, PAPER_MUTED, TOK, W, label, data, text, svg, motion

ROOT = D.ROOT
GEN = ROOT / "assets" / "generated"
CACHE = ROOT / "data" / "cache"
AMS = ZoneInfo("Europe/Amsterdam")


# ====================================================================== data
def load() -> dict:
    prof = yaml.safe_load((ROOT / "data" / "profile.yml").read_text(encoding="utf-8"))
    now = yaml.safe_load((ROOT / "data" / "now.yml").read_text(encoding="utf-8"))
    gh = json.loads((CACHE / "github.json").read_text(encoding="utf-8"))
    mr = json.loads((CACHE / "modrinth.json").read_text(encoding="utf-8"))
    status = json.loads((CACHE / "status.json").read_text(encoding="utf-8"))
    hist_p = ROOT / "data" / "modrinth-history.json"
    hist = json.loads(hist_p.read_text(encoding="utf-8")) if hist_p.exists() else []

    def ok(v):  # publish only confirmed facts
        return v["value"] if v.get("confirmed") else ""

    excl_lang = set(prof.get("languages_exclude_repos", []))
    excl_log = set(prof.get("log_exclude_repos", []))
    repos = {r["name"]: r for r in gh["repositories"]["nodes"]}
    code_repos = [r for r in repos.values() if r["name"] not in excl_lang and not r["isArchived"]]
    mrp = {p["slug"]: p for p in mr}

    rel_dl = sum(installs(rel) for r in code_repos for rel in r["releases"]["nodes"])
    releases = sum(1 for r in code_repos for rel in r["releases"]["nodes"] if not rel["isDraft"])
    versions = {v for p in mr for v in p["game_versions"]}

    langs: dict[str, int] = {}
    for r in code_repos:
        for e in r["languages"]["edges"]:
            langs[e["node"]["name"]] = langs.get(e["node"]["name"], 0) + e["size"]

    cc = gh["contributionsCollection"]
    ctx = {
        "prof": prof, "now": now, "gh": gh, "repos": repos, "mrp": mrp, "status": status, "hist": hist,
        "handle": ok(prof["identity"]["handle"]), "name": ok(prof["identity"]["display_name"]),
        "loc": ok(prof["identity"]["location"]), "role": ok(prof["identity"]["role_line"]),
        "web": ok(prof["links"]["website"]), "modrinth_url": ok(prof["links"]["modrinth"]),
        "discord": ok(prof["links"]["discord_handle"]),
        "mr_total": sum(p["downloads"] for p in mr), "mr_followers": sum(p["followers"] for p in mr),
        "mr_count": len(mr), "rel_dl": rel_dl, "releases": releases, "game_versions": len(versions),
        "public_repos": len(code_repos), "contrib": cc["contributionCalendar"]["totalContributions"],
        "since": gh["createdAt"][:4], "langs": langs, "calendar": cc["contributionCalendar"],
        "excl_log": excl_log,
    }
    ctx["focus"] = [fill_template(f["value"], ctx) for f in prof["focus_lines"] if f.get("confirmed") and f["value"]]
    return ctx


def fill_template(s: str, ctx: dict) -> str:
    def rep(m):
        slug, field = m.group(1).split(".")
        if field == "game_versions_count":
            return str(len(ctx["mrp"][slug]["game_versions"]))
        raise KeyError(m.group(0))
    return re.sub(r"\{([\w-]+\.\w+)\}", rep, s)


def stale(ctx: dict, *sources: str) -> str:
    """'' if every source is fresh, else 'STALE SINCE <date>'."""
    for s in sources:
        st = ctx["status"].get(s, {})
        if not st.get("ok"):
            return f"Stale since {(st.get('fetched_at') or '')[:10] or 'unknown'}"
    return ""


def installs(rel: dict) -> int:
    """Release-asset downloads that are real installs: skip updater metadata (latest*.yml, *.blockmap)."""
    return sum(a["downloadCount"] for a in rel["releaseAssets"]["nodes"]
               if not re.search(r"(\.ya?ml|\.blockmap)$", a.get("name", ""), re.I))


COL_B, COL_C = 140, 320  # shared x positions: label column, content column, detail column


def fit_desc(desc: str, width: float, lines: int = 2, size: float = 12) -> str:
    """Longest whole sentence, else clause, that fits; never a trailing ellipsis if it can be avoided."""
    def fits(s: str) -> bool:
        return not D.wrap(D.MONO, s, size, width, lines)[-1].endswith("...")
    if fits(desc):
        return desc
    parts = re.split(r"(?<=[.!?])\s+", desc)
    for k in range(len(parts) - 1, 0, -1):
        cand = " ".join(parts[:k])
        if fits(cand):
            return cand
    clauses = re.split(r",\s+", parts[0].rstrip("."))
    for k in range(len(clauses) - 1, 0, -1):
        cand = ", ".join(clauses[:k]) + "."
        if fits(cand):
            return cand
    return desc


def fmt(n: int) -> str:
    return f"{n:,}"


# ====================================================================== sections
def section_header(num: str, title: str, index: str, th: str) -> str:
    t = D.theme(th)
    h = 64
    s1, w1 = label(f"{num} / {title}", 0, 44, t["text"], size=11)
    s2, w2 = label(index, W, 44, t["muted"], anchor="end")
    line = f'<path stroke="{t["hairline"]}" d="M{w1 + 16:g} 40.5H{W - w2 - 16:g}"/>'
    return svg(W, h, f"{num} {title}", s1 + line + s2)


def hero(ctx: dict, build_month: str) -> str:
    H = 428
    # Photo window: 24 px from the frame on every side and from the text column. Crop avoids the
    # banner's text and its stray UI blocks (review 2026-12-08).
    wx, wy, ww, wh = 390, 36, 420, 356
    im = Image.open(ROOT / "assets" / "source" / "banner.jpg").convert("RGB").crop((950, 190, 1640, 775))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80, optimize=True, progressive=True)
    photo = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    sig = TOK["signal"]["light"]
    building = [i["name"] for i in ctx["now"]["items"] if i["status"] == "BUILDING"]
    b = [f'<rect width="{W}" height="{H}" fill="{PAPER}"/>',
         f'<defs>{D.dot_grid("dots", INK)}<clipPath id="win"><rect x="{wx}" y="{wy}" width="{ww}" height="{wh}"/></clipPath></defs>',
         '<rect x="24" y="64" width="342" height="276" fill="url(#dots)"/>',
         f'<rect class="hl" pathLength="1" x="12.5" y="12.5" width="{W - 25}" height="{H - 25}" fill="none" stroke="{INK}"/>',
         f'<image class="photo" x="{wx}" y="{wy}" width="{ww}" height="{wh}" preserveAspectRatio="xMidYMid slice" href="{photo}"/>',
         f'<rect class="hl2" pathLength="1" x="{wx + .5}" y="{wy + .5}" width="{ww - 1}" height="{wh - 1}" fill="none" stroke="{INK}"/>',
         f'<rect x="{wx + 1}" y="{wy + 1}" width="62" height="17" fill="{PAPER}"/>']
    add = lambda r: b.append(r[0])
    add(label("Fig. 01", wx + 8, wy + 14, INK, cls="lb"))
    add(label(f"{ctx['handle']} / profile", 36, 44, PAPER_MUTED, cls="lb"))
    add(label("Sheet 01 of 01", 366, 44, PAPER_MUTED, anchor="end", cls="lb"))
    b.append(f'<path class="hl2" pathLength="1" stroke="{INK}" d="M36 56.5H366"/>')
    add(text(D.DISPLAY, TOK["type"]["wordmark"], 76, 33, 148, fill=INK, tracking=-0.04, cls="wm", maxw=330))
    add(label(ctx["role"].replace(", ", " / "), 36, 180, INK, maxw=330, cls="a1"))
    rows = [("Loc", ctx["loc"]), ("Now", ", ".join(building) or "-"), ("Web", ctx["web"].split("//")[-1]),
            ("Rev", build_month)]
    for i, (k, v) in enumerate(rows):
        y = 232 + i * 24
        b.append(f'<path stroke="{PAPER_HAIR}" d="M36 {y - 16.5}H366"/>')
        add(label(k, 36, y, PAPER_MUTED, cls=f"a{i + 1}"))
        add(data(v, 104, y, INK, cls=f"a{i + 1}", maxw=262))
    b.append(f'<path stroke="{PAPER_HAIR}" d="M36 {232 + len(rows) * 24 - 16.5}H366"/>')
    bc, bw = D.code128(ctx["handle"], 36, 370, 22, 1.0, INK, cls="bc")
    b.append(bc)
    b.append(f'<rect class="scan" style="--bw:{bw:g}px" x="36" y="366" width="1" height="30" fill="{sig}"/>')
    add(label(f"Code 128 / {ctx['handle']}", 36 + bw + 12, 386, PAPER_MUTED, cls="bc"))
    b.append(D.crop_marks(wx, wy, ww, wh, INK, off=4))
    rx, ry = wx + 152.5, wy + 178.5  # the densest knot of ribbons
    b.append(D.reticle(rx, ry, sig, arm=18))
    E = D.EASE
    css = ".scan{opacity:0}" + motion(f"""
.hl{{stroke-dasharray:1;animation:draw .55s {E} both}}
.hl2{{stroke-dasharray:1;animation:draw .55s {E} .12s both}}
.photo{{animation:fade .5s {E} .1s both}}
.crop{{animation:fade .14s steps(2,end) .55s both}}
.wm{{animation:wipe .6s {E} .7s both}}
.a1{{animation:wipe .3s steps(10,end) 1.15s both}} .a2{{animation:wipe .3s steps(10,end) 1.22s both}}
.a3{{animation:wipe .3s steps(10,end) 1.29s both}} .a4{{animation:wipe .3s steps(10,end) 1.36s both}}
.lb{{animation:fade .2s {E} .45s both}}
.ret{{animation:lock .65s {E} 1.55s both}}
.bc{{animation:fade .01s steps(1,end) 1.1s both}}
.scan{{animation:scan .26s linear 2.15s forwards}}
{D.KEYFRAMES}
@keyframes lock{{0%{{transform:translate(-46px,28px);opacity:0}}20%{{opacity:1}}85%{{transform:translate(2px,0)}}100%{{transform:translate(0,0);opacity:1}}}}
@keyframes scan{{0%{{transform:translateX(0);opacity:1}}99%{{opacity:1}}100%{{transform:translateX(var(--bw));opacity:0}}}}
""")
    return svg(W, H, f"{TOK['type']['wordmark']} {ctx['role']}",
               "".join(b), css=css,
               desc=f"Spec sheet with the wordmark {TOK['type']['wordmark']}, location {ctx['loc']}, "
                    f"now building {', '.join(building)}, and a framed sky artwork with a red reticle.")


def focus(ctx: dict, th: str) -> str:
    t = D.theme(th)
    H, P = 32, 4.5
    lines = ctx["focus"]
    T = P * len(lines)
    b = [label("Focus", 0, 21, t["muted"])[0]]
    css_static, css_anim = [], []
    for i, s in enumerate(lines):
        p, w = data(s, COL_B, 21, t["text"])
        n = max(len(s), 1)
        b.append(f'<g class="l l{i}">{p}<g class="cur" style="--w:{-w:g}px"><rect class="blink" x="{COL_B + w + 3:g}" y="9" width="7" height="14" fill="{t["accent"]}"/></g></g>')
        if i:
            css_static.append(f".l{i}{{opacity:0}}")
        type_pc = 0.9 / T * 100
        show_pc = (P - 0.25) / T * 100
        end_pc = P / T * 100
        css_anim.append(
            f".l{i}{{animation:slot{i} {T:g}s linear {i * P:g}s infinite both}}"
            f".l{i} .cur{{animation:cur{i} {T:g}s linear {i * P:g}s infinite both}}"
            f"@keyframes slot{i}{{0%{{opacity:1;clip-path:inset(0 100% 0 0);animation-timing-function:steps({n},end)}}"
            f"{type_pc:.3f}%{{clip-path:inset(0 -20px 0 0)}}{show_pc:.3f}%{{opacity:1;clip-path:inset(0 -20px 0 0)}}"
            f"{end_pc:.3f}%{{opacity:0;clip-path:inset(0 -20px 0 0)}}100%{{opacity:0}}}}"
            f"@keyframes cur{i}{{0%{{transform:translateX(var(--w));animation-timing-function:steps({n},end)}}"
            f"{type_pc:.3f}%{{transform:translateX(0)}}100%{{transform:translateX(0)}}}}")
    css = "".join(css_static) + motion(".blink{animation:blink 1s steps(1,end) infinite}"
                                       "@keyframes blink{50%{opacity:0}}" + "".join(css_anim))
    return svg(W, H, "Focus: " + " / ".join(lines), "".join(b), css=css)


def now_row(item: dict, th: str, first: bool, desc_x: float) -> str:
    t = D.theme(th)
    H = 44
    st = item["status"]
    col = {"BUILDING": t["accent"], "SHIPPED": t["text"], "PAUSED": t["muted"]}.get(st, t["muted"])
    b = []
    if first:
        b.append(f'<path stroke="{t["hairline"]}" d="M0 .5H{W}"/>')
    b.append(f'<path stroke="{t["hairline"]}" d="M0 {H - .5}H{W}"/>')
    b.append(f'<rect x=".5" y="12.5" width="83" height="19" fill="none" stroke="{col}"/>')
    b.append(label(st, 42, 26, col, anchor="middle")[0])
    b.append(text(D.DISPLAY, item["name"], 20, COL_B, 29, fill=t["text"], tracking=-0.02)[0])
    b.append(data(item["what"], desc_x, 28, t["muted"], maxw=W - desc_x - 24)[0])
    if item.get("link"):
        b.append(f'<path fill="none" stroke="{t["muted"]}" d="M{W - 12} 18.5h6v6M{W - 6} 18.5l-7 7"/>')
    return svg(W, H, f"{st}: {item['name']}, {item['what']}", "".join(b))


# Phone layouts (Lucio, 2026-12-08, option c): served by <picture> below MOBILE_BP via their own
# <source>. Drawn on a 340-unit canvas so 13 px text stays ~11-13 px on a 293-343 px column.
MW, MOBILE_BP = 340, 520


def now_row_m(item: dict, th: str, first: bool) -> str:
    t = D.theme(th)
    st = item["status"]
    col = {"BUILDING": t["accent"], "SHIPPED": t["text"], "PAUSED": t["muted"]}.get(st, t["muted"])
    lines = D.wrap(D.MONO, item["what"], 13, MW, 2)
    H = 78 + 18 * len(lines)
    b = [f'<path stroke="{t["hairline"]}" d="M0 .5H{MW}"/>'] if first else []
    b.append(f'<path stroke="{t["hairline"]}" d="M0 {H - .5}H{MW}"/>')
    b.append(f'<rect x=".5" y="12.5" width="83" height="19" fill="none" stroke="{col}"/>')
    b.append(label(st, 42, 26, col, anchor="middle")[0])
    if item.get("link"):
        b.append(f'<path fill="none" stroke="{t["muted"]}" d="M{MW - 12} 16.5h6v6M{MW - 6} 16.5l-7 7"/>')
    b.append(text(D.DISPLAY, item["name"], 22, 0, 60, fill=t["text"], tracking=-0.02, maxw=MW)[0])
    for i, ln in enumerate(lines):
        b.append(data(ln, 0, 82 + 18 * i, t["muted"])[0])
    return svg(MW, H, f"{st}: {item['name']}, {item['what']}", "".join(b))


def log_m(ctx: dict, th: str) -> str:
    t = D.theme(th)
    ev = log_events(ctx)
    rh = 52
    b = [f'<path stroke="{t["hairline"]}" d="M0 .5H{MW}"/>']
    for i, (d, kind, what) in enumerate(ev):
        y = i * rh
        b.append(data(d, 0, y + 20, t["muted"])[0])
        b.append(label(kind, MW, y + 19, t["text"], anchor="end")[0])
        b.append(data(what, 0, y + 40, t["text"], maxw=MW)[0])
        b.append(f'<path stroke="{t["hairline"]}" d="M0 {y + rh - .5}H{MW}"/>')
    return svg(MW, len(ev) * rh, "Log: " + "; ".join(f"{d} {k} {w}" for d, k, w in ev), "".join(b))


def card(ctx: dict, i: int, spec: dict, th: str, right: bool) -> tuple[str, dict]:
    t = D.theme(th)
    CW, H = 423, 172
    ox = 8 if right else 0
    cw = 415
    repo = ctx["repos"].get(spec.get("repo", ""))
    mp = ctx["mrp"].get(spec.get("modrinth", ""))
    desc = (repo or {}).get("description") or (mp or {}).get("description") or ""
    kind = "Paper plugin" if mp else ((repo or {}).get("primaryLanguage") or {}).get("name", "")
    if mp and repo and repo.get("primaryLanguage"):
        kind = f"Paper plugin / {repo['primaryLanguage']['name']}"
    link = mp and not repo and f"https://modrinth.com/plugin/{mp['slug']}" or (repo or {}).get("url") or ""
    cells = []
    rels = [r for r in (repo or {}).get("releases", {}).get("nodes", []) if not r["isDraft"]]
    when = ""
    if mp and mp.get("_versions"):
        v = mp["_versions"][0]
        cells.append(("Version", v["version_number"]))
        when = v["date_published"][:10]
    elif rels:
        cells.append(("Release", rels[0]["tagName"]))
        when = rels[0]["publishedAt"][:10]
    elif repo:
        when = repo["pushedAt"][:10]
    dl = (mp or {}).get("downloads", 0) + sum(installs(r) for r in rels)
    if dl:
        cells.append(("Downloads", fmt(dl)))
    if mp:
        gv = mp["game_versions"]
        cells.append(("Minecraft", gv[0] if len(gv) == 1 else f"{gv[0]} to {gv[-1]}"))
    if repo and repo["stargazerCount"]:
        cells.append(("Stars", fmt(repo["stargazerCount"])))
    if repo and repo.get("licenseInfo"):
        cells.append(("License", repo["licenseInfo"]["spdxId"]))
    cells = cells[:3]
    b = [f'<rect x="{ox + .5}" y=".5" width="{cw - 1}" height="{H - 1}" fill="none" stroke="{t["hairline"]}"/>']
    b.append(label(f"P{i + 1:02d} / {kind}", ox + 16, 26, t["muted"], maxw=240)[0])
    if when:
        b.append(label(("Updated " if not cells or cells[0][0] not in ("Version", "Release") else "") + when,
                       ox + cw - 16, 26, t["muted"], anchor="end")[0])
    b.append(text(D.DISPLAY, spec["name"], 26, ox + 16, 62, fill=t["text"], tracking=-0.02, maxw=cw - 32)[0])
    for li, ln in enumerate(D.wrap(D.MONO, fit_desc(desc, cw - 32), 12, cw - 32, 2)):
        b.append(data(ln, ox + 16, 86 + li * 17, t["muted"], size=12)[0])
    b.append(f'<path stroke="{t["hairline"]}" d="M{ox} 118.5H{ox + cw}"/>')
    colw = (cw - 32) / 3
    for ci, (k, v) in enumerate(cells):
        x = ox + 16 + ci * colw
        b.append(label(k, x, 140, t["muted"])[0])
        b.append(data(v, x, 158, t["text"], maxw=colw - 8)[0])
    meta = {"link": link, "alt": f"{spec['name']}: {desc.rstrip('.')}. " + " · ".join(f"{k} {v}" for k, v in cells),
            "title": f"{spec['name']}: {desc}"}
    body = "".join(b)
    css = ""
    if right:
        # Stacked on narrow screens: drop the gutter offset so every card shares the left edge.
        body = f'<g class="rc">{body}</g>'
        css = "@media (max-width: 422px){.rc{transform:translateX(-8px)}}"
    return svg(CW, H, f"{spec['name']}", body, css=css, desc=meta["alt"]), meta


def odometer(value: str, x: float, base: float, size: float, fill: str, uid: str) -> tuple[str, str, float]:
    """Digit reels: every digit is a 0-9 strip that rolls to its value. Final frame without motion."""
    lh = size * 1.15
    adv = D.measure(D.DISPLAY, "0", size, tnum=True)
    defs, body, css = [], [], []
    cx = x
    for k, ch in enumerate(value):
        if ch.isdigit():
            d = int(ch)
            cid = f"{uid}{k}"
            defs.append(f'<clipPath id="{cid}"><rect x="{cx:g}" y="{base - size * .78:g}" width="{adv + 1:g}" height="{size * .84:g}"/></clipPath>')
            strip = "".join(text(D.DISPLAY, str(n), size, cx, base + n * lh, fill=fill, tnum=True)[0] for n in range(10))
            body.append(f'<g clip-path="url(#{cid})"><g class="reel r{cid}"><g transform="translate(0 {-d * lh:g})">{strip}</g></g></g>')
            css.append(f".r{cid}{{animation:roll{cid} {0.9 + 0.08 * k:.2f}s {D.EASE} {0.15 + 0.06 * k:.2f}s both}}"
                       f"@keyframes roll{cid}{{from{{transform:translateY({d * lh:g}px)}}to{{transform:translateY(0)}}}}")
            cx += adv
        else:
            p, w = text(D.DISPLAY, ch, size, cx, base, fill=fill, tnum=True)
            body.append(p)
            cx += w
    return "".join(defs), "".join(body), "".join(css)


def modrinth(ctx: dict, th: str) -> str:
    t = D.theme(th)
    H = 198 if len(ctx["hist"]) >= 14 else 116
    mr = sorted(ctx["mrp"].values(), key=lambda p: -p["downloads"])
    names = {f["modrinth"]: f["name"] for f in ctx["prof"]["projects_shortlist"]["featured"] if f.get("modrinth")}
    b = [label("Downloads, all plugins", 0, 14, t["muted"])[0]]
    defs, body, css = odometer(fmt(ctx["mr_total"]), 0, 80, 64, t["text"], "o")
    b.append(f"<defs>{defs}</defs>{body}")
    b.append(label(f"{ctx['mr_count']} plugins / {ctx['mr_followers']} followers", 0, 110, t["muted"])[0])
    top = max(p["downloads"] for p in mr) or 1
    x0, bar0, bar1 = 360, 540, 772
    for i, p in enumerate(mr):
        y = 14 + i * 26
        b.append(data(names.get(p["slug"], p["title"]), x0, y, t["text"], size=12, maxw=bar0 - x0 - 16)[0])
        b.append(f'<path stroke="{t["hairline"]}" d="M{bar0} {y - 4.5}H{bar1}"/>')
        bw = max(2, (bar1 - bar0) * p["downloads"] / top)
        b.append(f'<rect class="bar" x="{bar0}" y="{y - 8}" width="{bw:.1f}" height="7" fill="{t["accent_graphic"]}"/>')
        b.append(data(fmt(p["downloads"]), W, y, t["text"], size=12, anchor="end")[0])
    hist = ctx["hist"]
    if len(hist) >= 14:
        b.append(f'<path stroke="{t["hairline"]}" d="M0 134.5H{W}"/>')
        vals = [h["total"] for h in hist]
        lo, hi = min(vals), max(vals)
        pts = " ".join(f"{(W - 1) * i / (len(vals) - 1):.1f},{190 - 36 * ((v - lo) / ((hi - lo) or 1)):.1f}"
                       for i, v in enumerate(vals))
        b.append(f'<polyline fill="none" stroke="{t["accent_graphic"]}" stroke-width="1.25" points="{pts}"/>')
        b.append(label(f"Daily since {hist[0]['date']}", 0, 150, t["muted"])[0])
        b.append(label(f"+{fmt(vals[-1] - vals[0])}", W, 150, t["text"], anchor="end")[0])
    css += ".bar{transform-box:fill-box;transform-origin:left}"
    return svg(W, H, f"{fmt(ctx['mr_total'])} downloads across {ctx['mr_count']} Modrinth plugins",
               "".join(b), css=motion(css + "@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}"
                                      ".bar{animation:grow .8s " + D.EASE + " .4s both}"),
               desc=", ".join(f"{names.get(p['slug'], p['title'])} {fmt(p['downloads'])}" for p in mr))


def signal(ctx: dict, th: str) -> str:
    t = D.theme(th)
    # Only numbers that appear nowhere else on the page (review 2026-12-08).
    cells = [("Releases", fmt(ctx["releases"])), ("Release downloads", fmt(ctx["rel_dl"])),
             ("Public repos", fmt(ctx["public_repos"])), ("On GitHub since", ctx["since"])]
    cw, ch = W / 4, 64
    H = ch + 1
    b = [f'<path stroke="{t["hairline"]}" d="M0 .5H{W}M0 {H - .5}H{W}'
         + "".join(f"M{round(cw * k) + .5:g} 0V{H}" for k in (1, 2, 3)) + '"/>']
    for k, (lab, val) in enumerate(cells):
        x, y = (k % 4) * cw + (0 if k % 4 == 0 else 12), (k // 4) * ch
        b.append(label(lab, x, y + 20, t["muted"], maxw=cw - 20)[0])
        b.append(text(D.DISPLAY, val, 28, x, y + 52, fill=t["text"], tnum=True, tracking=-0.01)[0])
    return svg(W, H, "Signal: " + ", ".join(f"{a} {v}" for a, v in cells), "".join(b))


def languages(ctx: dict, th: str) -> str:
    t = D.theme(th)
    ramp = ([TOK["sky"]["deep"], TOK["sky"]["600"], TOK["sky"]["500"], TOK["sky"]["400"], TOK["lilac"]["500"], TOK["neutral"]["400"]]
            if th == "light" else
            [TOK["sky"]["300"], TOK["sky"]["400"], TOK["sky"]["500"], TOK["sky"]["600"], TOK["lilac"]["300"], TOK["neutral"]["500"]])
    tot = sum(ctx["langs"].values()) or 1
    top = sorted(ctx["langs"].items(), key=lambda kv: -kv[1])
    items = top[:5] + ([("Other", sum(v for _, v in top[5:]))] if len(top) > 5 else [])
    H = 76
    b = [label("Languages / share of code bytes, public repos", 0, 14, t["muted"])[0]]
    x = 0.0
    for i, (nm, v) in enumerate(items):
        w = (W - 2 * (len(items) - 1)) * v / tot
        b.append(f'<rect x="{x:.2f}" y="26" width="{max(w, 1):.2f}" height="10" fill="{ramp[i]}"/>')
        x += w + 2
    lx = 0.0
    for i, (nm, v) in enumerate(items):
        b.append(f'<rect x="{lx:.1f}" y="54" width="8" height="8" fill="{ramp[i]}"/>')
        p, w = label(f"{nm} {100 * v / tot:.1f}%", lx + 14, 62, t["text"])
        b.append(p)
        lx += 14 + w + 22
    return svg(W, H, "Languages: " + ", ".join(f"{n} {100 * v / tot:.1f}%" for n, v in items), "".join(b))


def contrib(ctx: dict, th: str) -> str:
    t = D.theme(th)
    cal = ctx["calendar"]
    lv = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
    weeks = cal["weeks"]
    pitch = min(16, (W + 3) // len(weeks))
    cell = pitch - 3
    gw = len(weeks) * pitch - 3
    gx, gy = 0, 44
    H = gy + 7 * pitch + 28
    days = [(wi, d) for wi, w in enumerate(weeks) for d in w["contributionDays"]]
    b = []
    for wi, d in days:
        b.append(f'<rect x="{gx + wi * pitch:g}" y="{gy + d["weekday"] * pitch:g}" width="{cell}" height="{cell}" '
                 f'fill="{t["contrib_ramp"][lv[d["contributionLevel"]]]}"/>')
    last, lastx = None, -99.0
    for wi, w in enumerate(weeks):
        mth = date.fromisoformat(w["contributionDays"][0]["date"]).strftime("%b")
        x = gx + wi * pitch
        if mth != last and x - lastx > 34 and x < gx + gw - 30:
            b.append(label(mth, x, gy + 7 * pitch + 16, t["muted"])[0])
            lastx = x
        last = mth
    b.append(label("Contributions / last 12 months", gx, 14, t["muted"])[0])
    b.append(label(f"Total {cal['totalContributions']}", gx + gw, 14, t["text"], anchor="end")[0])
    title = f"Contribution grid, last 12 months: {cal['totalContributions']} contributions"
    css = ""
    if any(d["contributionCount"] for _, d in days):
        pw, peak = max(days, key=lambda p: (p[1]["contributionCount"], p[1]["date"]))
        cx, cy = gx + pw * pitch + cell / 2, gy + peak["weekday"] * pitch + cell / 2
        sig = t["signal"]
        txt = f"Peak {peak['date']} / {peak['contributionCount']} contrib."
        lw = D.measure(D.MONO, txt.upper(), 10, 0.08)
        right = cx + 8 + lw <= W - 4
        b.append(f'<path class="ld" pathLength="1" stroke="{sig}" d="M{cx:g} {cy - 10:g}V28"/>')
        b.append(label(txt, cx + 8 if right else cx - 8, 32, sig, anchor="start" if right else "end", cls="pk")[0])
        b.append(f'<g class="sweep" style="--from:{gx - cx:g}px">{D.reticle(cx, cy, sig, gap=3, arm=6, box=9, bracket=3, cls="r")}</g>')
        title += f", peak {peak['date']} with {peak['contributionCount']}"
        css = motion(f""".sweep{{animation:sweep 1.5s {D.EASE} .3s both}}
.ld{{stroke-dasharray:1;animation:draw .3s {D.EASE} 1.85s both}} .pk{{animation:wipe .35s steps(14,end) 2.05s both}}
@keyframes sweep{{0%{{transform:translateX(var(--from))}}88%{{transform:translateX(2px)}}100%{{transform:translateX(0)}}}}
{D.KEYFRAMES}""")
    return svg(W, H, title, "".join(b), css=css)


def stack(ctx: dict, th: str) -> str:
    t = D.theme(th)
    st = ctx["prof"]["stack"]
    groups = [(g.title(), st.get(g) or []) for g in ("languages", "platforms", "infra", "security")] if st.get("confirmed") else []
    groups = [(g, items) for g, items in groups if items]
    b, y = [f'<path stroke="{t["hairline"]}" d="M0 .5H{W}"/>'], 0
    for g, items in groups:
        y += 21
        b.append(label(g, 0, y - 1, t["muted"])[0])
        x = COL_B
        for it in items:
            w = D.measure(D.MONO, it, 13)
            if x + w > W:
                x, y = COL_B, y + 22
            b.append(data(it, x, y, t["text"])[0])
            x += w + 24
        y += 11
        b.append(f'<path stroke="{t["hairline"]}" d="M0 {y - .5}H{W}"/>')
    H = y
    return svg(W, H, "Stack: " + "; ".join(f"{g}: {', '.join(i)}" for g, i in groups), "".join(b))


def log_events(ctx: dict) -> list[tuple[str, str, str]]:
    ev = []
    for r in ctx["repos"].values():
        if r["name"] in ctx["excl_log"]:
            continue
        ev.append((r["createdAt"][:10], "New repo", r["name"]))
        for rel in r["releases"]["nodes"]:
            if not rel["isDraft"] and rel["publishedAt"]:
                ev.append((rel["publishedAt"][:10], "Release", f"{r['name']} {rel['tagName']}"))
    for p in ctx["mrp"].values():
        for v in p.get("_versions", []):
            ev.append((v["date_published"][:10], "Modrinth", f"{p['title']} {v['version_number']}"))
    seen, out = set(), []
    for e in sorted(ev, key=lambda e: e[0], reverse=True):
        if (e[0], e[2]) not in seen:
            seen.add((e[0], e[2]))
            out.append(e)
    return out[:5]


def log(ctx: dict, th: str) -> str:
    t = D.theme(th)
    ev = log_events(ctx)
    rh = 32
    b = [f'<path stroke="{t["hairline"]}" d="M0 .5H{W}"/>']
    for i, (d, kind, what) in enumerate(ev):
        y = i * rh + 21
        b.append(data(d, 0, y, t["muted"])[0])
        b.append(label(kind, COL_B, y - 1, t["text"])[0])
        b.append(data(what, COL_C, y, t["text"], maxw=W - COL_C)[0])
        b.append(f'<path stroke="{t["hairline"]}" d="M0 {(i + 1) * rh - .5}H{W}"/>')
    return svg(W, len(ev) * rh, "Log: " + "; ".join(f"{d} {k} {w}" for d, k, w in ev), "".join(b))


def footer(ctx: dict, th: str, stamp: str) -> str:
    t = D.theme(th)
    b = [f'<path class="hl" pathLength="1" stroke="{t["hairline"]}" d="M0 12.5H{W}"/>',
         label(stamp, 0, 36, t["muted"])[0],
         label("NL", W, 36, t["muted"], anchor="end")[0]]
    css = motion(f".hl{{stroke-dasharray:1;animation:draw 1.2s {D.EASE} both}}{D.KEYFRAMES}")
    return svg(W, 48, "Build stamp: " + stamp, "".join(b), css=css)


def avatar(th: str) -> bytes:
    """Circle crop of the prepared avatar with a hairline ring and a red reticle at the iris."""
    S = 4
    size = 240
    src = Image.open(ROOT / "assets" / "prepared" / "avatar-500.png").convert("RGB").resize((size * S, size * S), Image.LANCZOS)
    mask = Image.new("L", src.size, 0)
    ImageDraw.Draw(mask).ellipse((6 * S, 6 * S, (size - 6) * S, (size - 6) * S), fill=255)
    out = Image.new("RGBA", src.size, (0, 0, 0, 0))
    out.paste(src, (0, 0), mask)
    dr = ImageDraw.Draw(out)
    ring = D.theme(th)["hairline"] if th == "light" else D.theme(th)["muted"]
    dr.ellipse((1 * S, 1 * S, (size - 1) * S, (size - 1) * S), outline=ring, width=S)
    sig = TOK["signal"][th]
    cx, cy = 237 / 553 * size * S, 232 / 553 * size * S  # iris centre on the original 553 px artwork
    box, arm, w = 22 * S, 6 * S, int(1.5 * S)
    for sx, sy in [(-1, -1), (1, -1), (-1, 1), (1, 1)]:
        px, py = cx + sx * box, cy + sy * box
        dr.line([(px, py - sy * arm), (px, py), (px - sx * arm, py)], fill=sig, width=w)
    out = out.resize((size, size), Image.LANCZOS)
    out = out.quantize(colors=192, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def motifs() -> str:
    t = D.theme("light")
    b = [label("Motif kit / generated by scripts/build.py", 0, 16, t["muted"])[0],
         D.crop_marks(30, 50, 60, 40, INK), f'<rect x="130.5" y="50.5" width="60" height="40" fill="none" stroke="{INK}"/>',
         f'<defs>{D.dot_grid("g", INK, .2)}</defs><rect x="230" y="40" width="96" height="64" fill="url(#g)"/>',
         D.code128("LucioTD", 360, 50, 30, 1, INK)[0], D.glitch_bar(500, 66, INK),
         D.reticle(640, 70, TOK["signal"]["light"])]
    for x, s in [(30, "Crop marks"), (130, "Hairline frame"), (230, "Dot grid"), (360, "Code 128"), (500, "Glitch bar"), (612, "Reticle")]:
        b.append(label(s, x, 126, t["muted"])[0])
    return svg(W, 140, "Motif kit", "".join(b))


# ====================================================================== README
def pic(base: str, alt: str, w: int, h: int, title: str = "", mobile: bool = False) -> str:
    tt = f' title="{D.esc(title)}"' if title else ""
    # Phone sources name both width and scheme: if a script ever drops the combined query,
    # the browser falls through to the desktop sources, never to the wrong theme.
    m = (f'<source media="(max-width: {MOBILE_BP}px) and (prefers-color-scheme: dark)" srcset="assets/generated/{base}-m-dark.svg">'
         f'<source media="(max-width: {MOBILE_BP}px) and (prefers-color-scheme: light)" srcset="assets/generated/{base}-m-light.svg">') if mobile else ""
    return (f'<picture>{m}<source media="(prefers-color-scheme: dark)" srcset="assets/generated/{base}-dark.svg">'
            f'<source media="(prefers-color-scheme: light)" srcset="assets/generated/{base}-light.svg">'
            # No height: images inside <picture> get no height:auto from GitHub, so a fixed height
            # letterboxes them once the column is narrower than 846 (QA at 375 px, 2026-12-08).
            f'<img src="assets/generated/{base}-light.svg" width="{w}" alt="{D.esc(alt)}"{tt}></picture>')


def size_of(svg_text: str) -> tuple[int, int]:
    m = re.search(r'width="([\d.]+)" height="([\d.]+)"', svg_text)
    return round(float(m.group(1))), round(float(m.group(2)))


def build(force: bool) -> int:
    ctx = load()
    today = datetime.now(AMS)
    build_month = f"{today:%Y.%m}"
    sha = os.environ.get("GITHUB_SHA") or subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip() or "local"
    stamp = f"Rev {build_month} / build {sha[:7]} / {today:%Y-%m-%d %H:%M %Z}"

    out: dict[str, str | bytes] = {}
    alts: dict[str, str] = {}

    def put(name, content, alt=""):
        out[name] = content
        alts[name] = alt

    put("hero.svg", hero(ctx, build_month))
    nowtxt = (ROOT / "data" / "now.yml").read_bytes()
    stamp_p = CACHE / "now_stamp.json"
    ns = json.loads(stamp_p.read_text(encoding="utf-8")) if stamp_p.exists() else {}
    h = hashlib.sha256(nowtxt).hexdigest()
    if ns.get("sha256") != h:
        ns = {"sha256": h, "date": today.date().isoformat()}
    for th in D.THEMES:
        put(f"focus-{th}.svg", focus(ctx, th))
        put(f"sec-now-{th}.svg", section_header("01", "Now", f"Updated {ns['date']}", th))
        put(f"sec-projects-{th}.svg", section_header("02", "Projects", stale(ctx, "github", "modrinth") or "GitHub + Modrinth", th))
        hist0 = ctx["hist"][0]["date"] if ctx["hist"] else today.date().isoformat()
        put(f"sec-modrinth-{th}.svg", section_header("03", "Modrinth", stale(ctx, "modrinth") or f"Daily since {hist0}", th))
        put(f"sec-signal-{th}.svg", section_header("04", "Signal", stale(ctx, "github") or "GitHub", th))
        put(f"sec-stack-{th}.svg", section_header("05", "Stack", "Self-reported", th))
        put(f"sec-log-{th}.svg", section_header("06", "Log", stale(ctx, "github", "modrinth") or "GitHub + Modrinth", th))
        names_w = max(D.measure(D.DISPLAY, it["name"], 20, -0.02) for it in ctx["now"]["items"])
        desc_x = max(COL_C, -(-(COL_B + names_w + 24) // 8) * 8)
        for i, item in enumerate(ctx["now"]["items"]):
            put(f"now-{i}-{th}.svg", now_row(item, th, i == 0, desc_x))
            put(f"now-{i}-m-{th}.svg", now_row_m(item, th, i == 0))
        for i, spec in enumerate(ctx["prof"]["projects_shortlist"]["featured"][:6]):
            s, meta = card(ctx, i, spec, th, right=i % 2 == 1)
            put(f"card-{i}-{th}.svg", s)
            ctx.setdefault("cards", {})[i] = meta
        put(f"modrinth-{th}.svg", modrinth(ctx, th))
        put(f"signal-{th}.svg", signal(ctx, th))
        put(f"languages-{th}.svg", languages(ctx, th))
        put(f"contrib-{th}.svg", contrib(ctx, th))
        put(f"stack-{th}.svg", stack(ctx, th))
        put(f"log-{th}.svg", log(ctx, th))
        put(f"log-m-{th}.svg", log_m(ctx, th))
        put(f"footer-{th}.svg", footer(ctx, th, stamp))
        put(f"avatar-{th}.png", avatar(th))

    dims = {k: size_of(v) for k, v in out.items() if k.endswith(".svg")}
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), undefined=StrictUndefined,
                      keep_trailing_newline=True, autoescape=False)
    readme = env.get_template("README.md.j2").render(
        ctx=ctx, pic=pic, dims=dims, fmt=fmt, esc=D.esc, cards=ctx["cards"],
        alt=lambda n: D.esc(re.search(r"<title[^>]*>(.*?)</title>", out[n], re.S).group(1)),
        now_items=list(enumerate(ctx["now"]["items"])), log=log_events(ctx),
        n_cards=len(ctx["cards"]), security=ctx["prof"].get("security_text", {}),
        sections={k: v for k, v in ctx["prof"]["sections"].items()},
    )

    # no churn: compare everything except the footer stamp
    def same(name, content):
        p = GEN / name
        if not p.exists():
            return False
        old = p.read_bytes()
        return old == (content if isinstance(content, bytes) else content.encode("utf-8"))
    changed = [n for n, c in out.items() if not n.startswith("footer-") and not same(n, c)]
    readme_p = ROOT / "README.md"
    if not readme_p.exists() or readme_p.read_text(encoding="utf-8") != readme:
        changed.append("README.md")
    (CACHE / "now_stamp.json").write_text(json.dumps(ns) + "\n", encoding="utf-8")
    if not changed and not force:
        print("build: no changes")
        return 0
    GEN.mkdir(parents=True, exist_ok=True)
    for old in GEN.iterdir():
        if old.name not in out:
            old.unlink()
    for n, c in out.items():
        (GEN / n).write_bytes(c if isinstance(c, bytes) else c.encode("utf-8"))
    readme_p.write_text(readme, encoding="utf-8")
    (ROOT / "design" / "motifs.svg").write_text(motifs(), encoding="utf-8")
    print(f"build: wrote {len(out)} assets + README ({len(changed)} changed: {', '.join(changed[:6])}{'...' if len(changed) > 6 else ''})")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    raise SystemExit(build(ap.parse_args().force))
