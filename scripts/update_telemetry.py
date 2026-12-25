#!/usr/bin/env python3
"""Fetch public GitHub telemetry for Tederbot and generate dark/light SVG cards."""

from __future__ import annotations

import html
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API_BASE = "https://api.github.com"
WIB = timezone(timedelta(hours=7))
USER_AGENT = "Tederbot-Telemetry-Sync/2.1 (+https://github.com/Tederbot/Tederbot)"


def github_get(path: str, token: str | None) -> dict | list:
    """Perform an authenticated (or anonymous) GitHub REST API GET request."""
    url = f"{API_BASE}{path}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API {exc.code} for {path}: {body[:200]}") from exc


def parse_iso_wib(iso_str: str) -> datetime:
    """Parse ISO-8601 UTC timestamp string into WIB datetime."""
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return dt.astimezone(WIB)


def truncate(text: str, max_len: int = 72) -> str:
    clean = " ".join(text.splitlines()).strip()
    return clean if len(clean) <= max_len else clean[: max_len - 1].rstrip() + "…"


def fetch_all_prs(username: str, token: str | None) -> tuple[int, list[dict]]:
    """Fetch public PRs authored by username via GitHub Search API (up to 300)."""
    query = urllib.parse.quote(f"author:{username} type:pr")
    items: list[dict] = []
    total_count = 0

    for page in range(1, 4):
        data = github_get(
            f"/search/issues?q={query}&sort=created&order=desc&per_page=100&page={page}",
            token,
        )
        if not isinstance(data, dict):
            break
        total_count = int(data.get("total_count", 0))
        page_items = data.get("items", [])
        if not page_items:
            break
        items.extend(page_items)
        if len(items) >= total_count or len(page_items) < 100:
            break

    return total_count, items


def build_event_entry(event: dict) -> dict[str, str]:
    """Convert a public GitHub event into a normalized activity entry."""
    etype = event.get("type", "Event").replace("Event", "")
    repo = event.get("repo", {}).get("name", "unknown/repo")
    created_wib = parse_iso_wib(event["created_at"]).strftime("%b %d · %H:%M WIB")
    payload = event.get("payload", {})

    detail = etype
    if etype == "Push":
        commits = len(payload.get("commits", []))
        branch = str(payload.get("ref", "")).replace("refs/heads/", "")
        detail = f"Pushed {commits} commit(s) to {branch}" if commits else f"Pushed to {branch}"
    elif etype == "Create":
        ref_type = payload.get("ref_type", "ref")
        ref = payload.get("ref") or repo
        detail = f"Created {ref_type} {ref}"
    elif etype == "Fork":
        detail = "Forked repository"
    elif etype == "Watch":
        detail = "Starred repository"
    elif etype == "Member":
        action = payload.get("action", "updated")
        detail = f"Collaborator {action}"
    elif etype == "Issues":
        action = payload.get("action", "updated")
        num = payload.get("issue", {}).get("number", "")
        detail = f"Issue #{num} {action}"
    elif etype == "PullRequest":
        action = payload.get("action", "updated")
        num = payload.get("pull_request", {}).get("number", "")
        detail = f"PR #{num} {action}"

    return {
        "kind": etype,
        "target": repo,
        "summary": truncate(detail),
        "time": created_wib,
    }


def render_banner_svg(theme: str, created_label: str) -> str:
    """Render a crisp, dark/light-aware header banner SVG."""
    if theme == "dark":
        bg = "#0d1117"
        card_grad_end = "#121821"
        border = "#21262d"
        dot = "#21262d"
        fg = "#f0f6fc"
        muted = "#8b949e"
        subtle = "#6e7681"
        accent = "#3fb950"
        accent_soft = "#162b1f"
        accent_border = "#238636"
        pill_bg = "#161b22"
        pill_border = "#30363d"
        pill_fg = "#c9d1d9"
        icon_bg = "#161b22"
    else:
        bg = "#ffffff"
        card_grad_end = "#f6f8fa"
        border = "#d0d7de"
        dot = "#e5e9ef"
        fg = "#1f2328"
        muted = "#59636e"
        subtle = "#656d76"
        accent = "#1a7f37"
        accent_soft = "#dafbe1"
        accent_border = "#4ac26b"
        pill_bg = "#f6f8fa"
        pill_border = "#d0d7de"
        pill_fg = "#24292f"
        icon_bg = "#f6f8fa"

    created_esc = html.escape(created_label)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="200" viewBox="0 0 900 200" fill="none" role="img" aria-label="Tederbot — Automated coding and PR bot for @Tederby">
  <defs>
    <linearGradient id="bg-{theme}" x1="0" y1="0" x2="900" y2="200" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{bg}"/>
      <stop offset="100%" stop-color="{card_grad_end}"/>
    </linearGradient>
    <pattern id="dots-{theme}" x="0" y="0" width="20" height="20" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1.1" fill="{dot}"/>
    </pattern>
  </defs>

  <rect x="0.5" y="0.5" width="899" height="199" rx="14" fill="url(#bg-{theme})" stroke="{border}"/>
  <rect x="1" y="1" width="898" height="198" rx="13.5" fill="url(#dots-{theme})" opacity="0.75"/>

  <!-- Left geometric bot mark -->
  <g transform="translate(36, 48)">
    <rect x="0" y="0" width="64" height="64" rx="14" fill="{icon_bg}" stroke="{pill_border}" stroke-width="1.2"/>
    <rect x="15" y="20" width="34" height="26" rx="7" stroke="{fg}" stroke-width="2.2" fill="none"/>
    <line x1="32" y1="12" x2="32" y2="20" stroke="{fg}" stroke-width="2.2" stroke-linecap="round"/>
    <circle cx="32" cy="10" r="2.5" fill="{accent}"/>
    <circle cx="25" cy="33" r="2.8" fill="{accent}"/>
    <circle cx="39" cy="33" r="2.8" fill="{accent}"/>
    <line x1="10" y1="33" x2="15" y2="33" stroke="{muted}" stroke-width="2" stroke-linecap="round"/>
    <line x1="49" y1="33" x2="54" y2="33" stroke="{muted}" stroke-width="2" stroke-linecap="round"/>
  </g>

  <!-- Title + native-style bot pill -->
  <g transform="translate(120, 48)">
    <text x="0" y="31" fill="{fg}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="34" font-weight="700" letter-spacing="-0.8">Tederbot</text>
    <g transform="translate(154, 9)">
      <rect x="0" y="0" width="44" height="24" rx="12" fill="{accent_soft}" stroke="{accent_border}" stroke-width="1"/>
      <text x="22" y="16" text-anchor="middle" fill="{accent}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="12" font-weight="600">bot</text>
    </g>
    <text x="0" y="60" fill="{muted}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="15.5" font-weight="400">Automated coding, maintenance, and PR bot for @Tederby</text>
  </g>

  <!-- Bottom metadata pills -->
  <g transform="translate(36, 144)">
    <rect x="0" y="0" width="186" height="28" rx="7" fill="{pill_bg}" stroke="{pill_border}"/>
    <circle cx="14" cy="14" r="3.5" fill="{accent}"/>
    <text x="26" y="18" fill="{pill_fg}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="12">maintainer: @Tederby</text>

    <rect x="198" y="0" width="194" height="28" rx="7" fill="{pill_bg}" stroke="{pill_border}"/>
    <text x="212" y="18" fill="{pill_fg}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="12">flow: fork → branch → pr</text>

    <rect x="404" y="0" width="160" height="28" rx="7" fill="{pill_bg}" stroke="{pill_border}"/>
    <text x="418" y="18" fill="{pill_fg}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="12">since: {created_esc}</text>

    <text x="828" y="18" text-anchor="end" fill="{subtle}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5">github.com/Tederbot</text>
  </g>
</svg>
"""


def render_telemetry_svg(
    theme: str,
    total_prs: int,
    open_prs: int,
    merged_prs: int,
    rejected_prs: int,
    merge_pct: float | None,
    decided_prs: int,
    public_repos: int,
    days_active: int,
    created_date: str,
    last_sync: str,
) -> str:
    """Render a clean 4-tile bento telemetry card SVG (dark or light)."""
    if theme == "dark":
        bg = "#0d1117"
        tile_bg = "#161b22"
        border = "#21262d"
        tile_border = "#30363d"
        fg = "#f0f6fc"
        muted = "#8b949e"
        subtle = "#6e7681"
        accent = "#3fb950"
        purple = "#a371f7"
        blue = "#58a6ff"
        bar_bg = "#21262d"
    else:
        bg = "#ffffff"
        tile_bg = "#f6f8fa"
        border = "#d0d7de"
        tile_border = "#d8dee4"
        fg = "#1f2328"
        muted = "#59636e"
        subtle = "#656d76"
        accent = "#1a7f37"
        purple = "#8250df"
        blue = "#0969da"
        bar_bg = "#e5e9ef"

    if merge_pct is not None:
        merge_val = f"{merge_pct:.0f}%" if merge_pct.is_integer() else f"{merge_pct:.1f}%"
        merge_sub = f"{merged_prs} of {decided_prs} decided"
        bar_width = max(4, int(round(164 * (merge_pct / 100.0))))
    elif open_prs > 0:
        merge_val = "—"
        merge_sub = f"{open_prs} open · 0 decided"
        bar_width = 0
    else:
        merge_val = "—"
        merge_sub = "no PRs decided yet"
        bar_width = 0

    pr_sub = f"{merged_prs} merged · {open_prs} open"
    if rejected_prs > 0:
        pr_sub += f" · {rejected_prs} closed"

    sync_esc = html.escape(last_sync)
    created_esc = html.escape(created_date)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="196" viewBox="0 0 900 196" fill="none" role="img" aria-label="Tederbot live telemetry summary">
  <rect x="0.5" y="0.5" width="899" height="195" rx="14" fill="{bg}" stroke="{border}"/>

  <!-- Tile 1: Pull Requests -->
  <g transform="translate(24, 24)">
    <rect x="0" y="0" width="198" height="110" rx="10" fill="{tile_bg}" stroke="{tile_border}"/>
    <text x="16" y="26" fill="{muted}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="12" font-weight="600">PULL REQUESTS</text>
    <text x="16" y="66" fill="{fg}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="32" font-weight="700">{total_prs}</text>
    <circle cx="20" cy="89" r="3.5" fill="{purple}"/>
    <text x="30" y="93" fill="{muted}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5">{html.escape(pr_sub)}</text>
  </g>

  <!-- Tile 2: Merge Rate -->
  <g transform="translate(238, 24)">
    <rect x="0" y="0" width="198" height="110" rx="10" fill="{tile_bg}" stroke="{tile_border}"/>
    <text x="16" y="26" fill="{muted}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="12" font-weight="600">MERGE RATE</text>
    <text x="16" y="64" fill="{fg}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="32" font-weight="700">{html.escape(merge_val)}</text>
    <rect x="16" y="74" width="164" height="5" rx="2.5" fill="{bar_bg}"/>
    <rect x="16" y="74" width="{bar_width}" height="5" rx="2.5" fill="{accent}"/>
    <text x="16" y="96" fill="{muted}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5">{html.escape(merge_sub)}</text>
  </g>

  <!-- Tile 3: Public Repos -->
  <g transform="translate(452, 24)">
    <rect x="0" y="0" width="198" height="110" rx="10" fill="{tile_bg}" stroke="{tile_border}"/>
    <text x="16" y="26" fill="{muted}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="12" font-weight="600">PUBLIC REPOS</text>
    <text x="16" y="66" fill="{fg}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="32" font-weight="700">{public_repos}</text>
    <circle cx="20" cy="89" r="3.5" fill="{blue}"/>
    <text x="30" y="93" fill="{muted}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5">fork &amp; PR workspaces</text>
  </g>

  <!-- Tile 4: Active Age -->
  <g transform="translate(666, 24)">
    <rect x="0" y="0" width="210" height="110" rx="10" fill="{tile_bg}" stroke="{tile_border}"/>
    <text x="16" y="26" fill="{muted}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="12" font-weight="600">ACTIVE AGE</text>
    <text x="16" y="66" fill="{fg}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="32" font-weight="700">{days_active}d</text>
    <circle cx="20" cy="89" r="3.5" fill="{accent}"/>
    <text x="30" y="93" fill="{muted}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5">online since {created_esc}</text>
  </g>

  <!-- Footer bar -->
  <line x1="24" y1="154" x2="876" y2="154" stroke="{border}"/>
  <circle cx="32" cy="174" r="3.5" fill="{accent}"/>
  <text x="44" y="178" fill="{muted}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5">Last synced {sync_esc}</text>
  <text x="876" y="178" text-anchor="end" fill="{subtle}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5">auto-generated SVG</text>
</svg>
"""


def render_activity_svg(theme: str, entries: list[dict[str, str]]) -> str:
    """Render a sleek Recent Activity feed card SVG (dark or light)."""
    if theme == "dark":
        bg = "#0d1117"
        border = "#21262d"
        divider = "#21262d"
        fg = "#f0f6fc"
        muted = "#8b949e"
        subtle = "#6e7681"
        badges = {
            "Merged": ("#241936", "#8957e5", "#d2a8ff"),
            "Open": ("#132a1c", "#238636", "#3fb950"),
            "Closed": ("#31161b", "#da3633", "#f85149"),
            "Push": ("#122338", "#1f6feb", "#58a6ff"),
            "Create": ("#122338", "#1f6feb", "#58a6ff"),
            "Fork": ("#122338", "#1f6feb", "#58a6ff"),
            "Watch": ("#2b2210", "#9e6a03", "#d29922"),
        }
        default_badge = ("#161b22", "#30363d", "#c9d1d9")
    else:
        bg = "#ffffff"
        border = "#d0d7de"
        divider = "#eaeef2"
        fg = "#1f2328"
        muted = "#59636e"
        subtle = "#656d76"
        badges = {
            "Merged": ("#fbefff", "#c297ff", "#8250df"),
            "Open": ("#dafbe1", "#4ac26b", "#1a7f37"),
            "Closed": ("#ffebe9", "#ff8182", "#cf222e"),
            "Push": ("#ddf4ff", "#54aeff", "#0969da"),
            "Create": ("#ddf4ff", "#54aeff", "#0969da"),
            "Fork": ("#ddf4ff", "#54aeff", "#0969da"),
            "Watch": ("#fff8c5", "#d4a72c", "#9a6700"),
        }
        default_badge = ("#f6f8fa", "#d0d7de", "#57606a")

    header_h = 48
    row_h = 56
    bottom_pad = 10
    total_h = header_h + row_h * max(1, len(entries)) + bottom_pad

    row_blocks: list[str] = []
    for idx, entry in enumerate(entries):
        y = header_h + idx * row_h
        kind = entry["kind"]
        badge_bg, badge_stroke, badge_fg = badges.get(kind, default_badge)
        target_esc = html.escape(truncate(entry["target"], 46))
        summary_esc = html.escape(truncate(entry["summary"], 72))
        time_esc = html.escape(entry["time"])
        kind_esc = html.escape(kind[:8])

        sep = ""
        if idx < len(entries) - 1:
            sep = f'  <line x1="24" y1="{y + row_h}" x2="876" y2="{y + row_h}" stroke="{divider}"/>'

        row_blocks.append(
            f"""  <g transform="translate(0, {y})">
    <rect x="24" y="16" width="76" height="24" rx="6" fill="{badge_bg}" stroke="{badge_stroke}" stroke-width="1"/>
    <text x="62" y="32" text-anchor="middle" fill="{badge_fg}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5" font-weight="600">{kind_esc}</text>
    <text x="116" y="24" fill="{fg}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="13" font-weight="600">{target_esc}</text>
    <text x="116" y="43" fill="{muted}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="12.5">{summary_esc}</text>
    <text x="876" y="32" text-anchor="end" fill="{subtle}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5">{time_esc}</text>
  </g>
{sep}"""
        )

    rows_svg = "\n".join(row_blocks)
    count_label = f"latest {len(entries)} events"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{total_h}" viewBox="0 0 900 {total_h}" fill="none" role="img" aria-label="Tederbot recent public activity">
  <rect x="0.5" y="0.5" width="899" height="{total_h - 1}" rx="14" fill="{bg}" stroke="{border}"/>

  <!-- Header -->
  <text x="24" y="30" fill="{muted}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="12" font-weight="600" letter-spacing="0.4">RECENT ACTIVITY</text>
  <text x="876" y="30" text-anchor="end" fill="{subtle}" font-family="ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace" font-size="11.5">{html.escape(count_label)}</text>
  <line x1="24" y1="{header_h}" x2="876" y2="{header_h}" stroke="{divider}"/>

{rows_svg}
</svg>
"""


def write_if_changed(path: Path, content: str) -> bool:
    """Write text to path only if content changed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.write_text(content, encoding="utf-8")
    return True


def sync_telemetry(username: str, token: str | None, repo_root: Path) -> bool:
    """Query GitHub API and write dark/light SVG cards."""
    now_wib = datetime.now(WIB)
    user = github_get(f"/users/{username}", token)
    if not isinstance(user, dict):
        raise RuntimeError("Unexpected response from /users endpoint")

    created_at = parse_iso_wib(user["created_at"])
    days_active = max(0, (now_wib.date() - created_at.date()).days)
    public_repos = int(user.get("public_repos", 0))

    total_prs, pr_items = fetch_all_prs(username, token)

    open_prs = 0
    merged_prs = 0
    rejected_prs = 0

    for item in pr_items:
        state = item.get("state")
        merged_at = item.get("pull_request", {}).get("merged_at")
        if state == "open":
            open_prs += 1
        elif merged_at:
            merged_prs += 1
        else:
            rejected_prs += 1

    decided_prs = merged_prs + rejected_prs
    merge_pct = (merged_prs / decided_prs) * 100.0 if decided_prs > 0 else None

    recent_entries: list[dict[str, str]] = []
    for item in pr_items[:5]:
        state = item.get("state")
        merged_at = item.get("pull_request", {}).get("merged_at")
        if state == "open":
            kind = "Open"
        elif merged_at:
            kind = "Merged"
        else:
            kind = "Closed"

        repo_name = item.get("repository_url", "").split("/repos/")[-1]
        number = item.get("number", "?")
        recent_entries.append(
            {
                "kind": kind,
                "target": f"{repo_name}#{number}",
                "summary": truncate(item.get("title", "Untitled PR")),
                "time": parse_iso_wib(item["created_at"]).strftime("%b %d · %H:%M WIB"),
            }
        )

    if len(recent_entries) < 5:
        events = github_get(f"/users/{username}/events/public?per_page=15", token)
        if isinstance(events, list):
            for ev in events:
                if len(recent_entries) >= 5:
                    break
                if ev.get("type") == "PullRequestEvent" and pr_items:
                    continue
                recent_entries.append(build_event_entry(ev))

    if not recent_entries:
        recent_entries.append(
            {
                "kind": "Idle",
                "target": f"{username}/{username}",
                "summary": "No recent public activity",
                "time": "—",
            }
        )

    last_sync = now_wib.strftime("%Y-%m-%d %H:%M WIB")
    created_date = created_at.strftime("%Y-%m-%d")
    created_label = created_at.strftime("%b %Y")

    assets_dir = repo_root / "assets"
    changed = False
    for theme in ("dark", "light"):
        banner_svg = render_banner_svg(theme, created_label)
        telemetry_svg = render_telemetry_svg(
            theme=theme,
            total_prs=total_prs,
            open_prs=open_prs,
            merged_prs=merged_prs,
            rejected_prs=rejected_prs,
            merge_pct=merge_pct,
            decided_prs=decided_prs,
            public_repos=public_repos,
            days_active=days_active,
            created_date=created_date,
            last_sync=last_sync,
        )
        activity_svg = render_activity_svg(theme, recent_entries)
        changed |= write_if_changed(assets_dir / f"banner-{theme}.svg", banner_svg)
        changed |= write_if_changed(assets_dir / f"telemetry-{theme}.svg", telemetry_svg)
        changed |= write_if_changed(assets_dir / f"activity-{theme}.svg", activity_svg)

    return changed


def main() -> int:
    username = os.environ.get("BOT_USERNAME", "Tederbot").strip() or "Tederbot"
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo_root = Path(__file__).resolve().parent.parent

    changed = sync_telemetry(username, token, repo_root)
    print(f"Telemetry synced for @{username} (changes written: {changed})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
