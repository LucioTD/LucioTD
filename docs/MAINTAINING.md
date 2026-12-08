# MAINTAINING.md

The profile rebuilds itself every 6 hours. You only touch YAML files. Never edit `README.md` or `assets/generated/` by hand: the next build overwrites them.

## Change what you're building (`data/now.yml`)

```yaml
items:
  - name: "Theta"
    what: "minimal staff plugin: web panel, Discord bot, Grim integration"
    status: BUILDING        # BUILDING | SHIPPED | PAUSED
    link: ""                # optional; adds a link and a small arrow
```

- Keep it to 3-5 items. BUILDING items also appear in the hero's NOW row.
- Push to `main`. The workflow runs on push and stamps "Updated <date>" itself.

## Swap a featured project (`data/profile.yml`)

```yaml
projects_shortlist:
  featured:
    - { name: ShieldStunFix, modrinth: shieldstunfix }          # Modrinth only
    - { name: Yoink, repo: Yoink }                              # GitHub only
    - { name: PermConflictWatchdog, repo: PermConflictWatchdog, modrinth: perm-conflict-watchdog }
```

- `repo` is the repo name under your account (must be public). `modrinth` is the project slug from its URL.
- Max 6, shown 2 per row in this order. Description, release, downloads, license and stars come from the APIs.
- To refresh the matching social preview: `uv run scripts/social.py`, then upload `assets/social/<repo>.png` in the repo's Settings > Social preview.

## Other things you can edit in `data/profile.yml`

| Key | Effect |
|---|---|
| `focus_lines` | The rotating line under the intro. `{shieldstunfix.game_versions_count}` is filled live. |
| `stack` | The 05 / STACK rows, plain mono text (no logos: DESIGN.md §8). |
| `uses.items`, `security_text`, `sections` | The three collapsible sections. |
| `languages_exclude_repos` | Repos left out of the language bar, the log and the cache. |

Only entries with `confirmed: true` are published.

## Change the accent (or any colour) everywhere

All colours live in `design/tokens.json`. For example, to change the accent:

1. Edit `theme.light.accent` / `accent_graphic` and `theme.dark.accent` / `accent_graphic` (and the `sky` ramp if you want the language bar to follow).
2. Run `uv run scripts/contrast.py`. It must say "all pairs pass" (text 4.5:1, graphics 3:1, on light, dark, dimmed and high-contrast canvases).
3. Run the build. Every SVG and the README update together.

Rules that still apply: no green, true greys only (R = G = B), red signal at most twice per screen.

## Run the build locally

Needs [uv](https://docs.astral.sh/uv/) and, for `fetch.py`, either `GITHUB_TOKEN` set or the GitHub CLI logged in (`gh auth login`).

**Windows (PowerShell or Git Bash)** and **Linux/macOS** use the same commands:

```sh
uv sync                              # first time: installs the pinned deps (+ Playwright for previews)
uv run scripts/fetch.py              # APIs -> data/cache/ (keeps the old cache if an API fails)
uv run scripts/build.py              # -> assets/generated/ + README.md (--force to rewrite everything)
uv run scripts/lint_content.py       # rules: no em dash, no green, outlined text, no data: outside the hero
uv run scripts/contrast.py
```

Preview it the way GitHub renders it (real Markdown API + GitHub's CSS + GitHub's image CSP headers):

```sh
uv run playwright install chromium firefox webkit   # first time only
uv run scripts/qa_render.py --quick                  # qa/shots/chromium_{light,dark}_846_motion.png
uv run scripts/qa_render.py                          # full matrix: 3 engines x 3 widths x 3 themes x motion
```

## Workflows

| File | When | What |
|---|---|---|
| `build.yml` | every 6 h at :17, on push to data/design/scripts/templates, by hand | fetch, build, lint, contrast, commit only if something changed |
| `health.yml` | Mondays | checks every README image and link and the data age; opens an issue on failure |
| `keepalive.yml` | 1st of each month | re-enables `build.yml` so GitHub's 60-day inactivity rule can't switch it off |
| `dependabot.yml` | weekly | bumps pinned actions and uv dependencies |

If a card footer says **STALE SINCE &lt;date&gt;**, an API has been failing; the last good numbers are still shown. Check the Actions log.
