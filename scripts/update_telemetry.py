#!/usr/bin/env python3
"""Fetch public GitHub telemetry for Tederbot and generate unified Archival Dispatch SVGs."""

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
USER_AGENT = "Tederbot-Telemetry-Sync/3.0 (+https://github.com/Tederbot/Tederbot)"

FONT_SERIF = "'Iowan Old Style', 'Palatino Linotype', 'Book Antiqua', Palatino, Georgia, 'Times New Roman', serif"
FONT_JP = "'Hiragino Mincho ProN', 'Yu Mincho', 'Noto Serif CJK JP', 'Source Han Serif', Georgia, serif"
FONT_MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"
FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"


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


def truncate(text: str, max_len: int = 76) -> str:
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
    """Convert a public GitHub event into a normalized dispatch log entry."""
    etype = event.get("type", "Event").replace("Event", "")
    repo = event.get("repo", {}).get("name", "unknown/repo")
    created_wib = parse_iso_wib(event["created_at"]).strftime("%b %d · %H:%M WIB").upper()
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


def render_dispatch_svg(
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
    created_label: str,
    last_sync: str,
    entries: list[dict[str, str]],
) -> str:
    """Render a unified Archival Dispatch Sheet SVG (Paper light or Night dark)."""
    if theme == "dark":
        bg = "#12110f"
        ink = "#e9e2d4"
        ink_muted = "#9f9688"
        ink_faint = "#736b60"
        rule = "#2d2923"
        rule_strong = "#e9e2d4"
        accent = "#d65745"
        accent_soft = "rgba(214, 87, 69, 0.14)"
        obi_bg = "#e9e2d4"
        obi_ink = "#12110f"
        obi_muted = "#5c554b"
        obi_inner = "#c6beb0"
    else:
        bg = "#f3efe6"
        ink = "#191714"
        ink_muted = "#5c554b"
        ink_faint = "#847b6f"
        rule = "#d5ccb9"
        rule_strong = "#191714"
        accent = "#b03122"
        accent_soft = "rgba(176, 49, 34, 0.08)"
        obi_bg = "#191714"
        obi_ink = "#f3efe6"
        obi_muted = "#a39a8c"
        obi_inner = "#3a352f"

    if merge_pct is not None:
        merge_val = f"{merge_pct:.0f}%" if merge_pct.is_integer() else f"{merge_pct:.1f}%"
        merge_sub = f"{merged_prs} of {decided_prs} decided"
    elif open_prs > 0:
        merge_val = "—"
        merge_sub = f"{open_prs} open · 0 decided"
    else:
        merge_val = "—"
        merge_sub = "no PRs decided yet"

    pr_sub = f"{merged_prs} merged · {open_prs} open"
    if rejected_prs > 0:
        pr_sub += f" · {rejected_prs} closed"

    total_prs_fmt = f"{total_prs:02d}"
    public_repos_fmt = f"{public_repos:02d}"
    entries_count_fmt = f"LATEST {len(entries):02d} {'ENTRY' if len(entries) == 1 else 'ENTRIES'}"

    log_header_y = 326
    log_start_y = 364
    row_h = 50
    row_blocks: list[str] = []

    for idx, entry in enumerate(entries):
        y = log_start_y + idx * row_h
        kind = entry["kind"]
        kind_upper = html.escape(kind[:8].upper())
        is_pr_highlight = kind in {"Merged", "Open"}
        tag_stroke = accent if is_pr_highlight else rule
        tag_fill = accent_soft if is_pr_highlight else "none"
        tag_fg = accent if is_pr_highlight else ink_muted

        target_esc = html.escape(truncate(entry["target"], 48))
        summary_esc = html.escape(truncate(entry["summary"], 76))
        time_esc = html.escape(entry["time"].upper())
        idx_label = f"{idx + 1:02d}"

        sep = ""
        if idx < len(entries) - 1:
            sep = (
                f'  <line x1="44" y1="{y + row_h}" x2="856" y2="{y + row_h}" '
                f'stroke="{rule}" stroke-width="0.75" stroke-dasharray="2 3"/>'
            )

        row_blocks.append(
            f"""  <g transform="translate(0, {y})">
    <text x="44" y="29" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="11">{idx_label}</text>
    <rect x="74" y="15" width="64" height="20" fill="{tag_fill}" stroke="{tag_stroke}" stroke-width="1"/>
    <text x="106" y="28.5" text-anchor="middle" fill="{tag_fg}" font-family="{FONT_MONO}" font-size="9.5" font-weight="600" letter-spacing="0.9">{kind_upper}</text>
    <text x="154" y="22" fill="{ink}" font-family="{FONT_MONO}" font-size="12" font-weight="600">{target_esc}</text>
    <text x="154" y="39" fill="{ink_muted}" font-family="{FONT_SANS}" font-size="11.5">{summary_esc}</text>
    <text x="856" y="29" text-anchor="end" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="10" letter-spacing="0.6">{time_esc}</text>
  </g>
{sep}"""
        )

    rows_svg = "\n".join(row_blocks)
    footer_rule_y = log_start_y + max(1, len(entries)) * row_h + 4
    footer_text_y = footer_rule_y + 25
    total_h = footer_rule_y + 66
    frame_h = total_h - 37

    created_upper = html.escape(created_label.upper())
    created_date_esc = html.escape(created_date)
    sync_upper = html.escape(last_sync.upper())

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{total_h}" viewBox="0 0 900 {total_h}" fill="none" role="img" aria-label="Tederbot — Archival Dispatch Sheet for @Tederby">
  <!-- Full-bleed Paper / Night surface -->
  <rect x="0" y="0" width="900" height="{total_h}" fill="{bg}"/>

  <!-- Outer archival plate margin frame -->
  <rect x="18.5" y="18.5" width="863" height="{frame_h}" fill="none" stroke="{rule}" stroke-width="1"/>

  <!-- ZONE 1: MASTHEAD -->
  <line x1="44" y1="44" x2="856" y2="44" stroke="{rule_strong}" stroke-width="1.5"/>

  <!-- Hanko seal mark (機) + editorial kicker -->
  <g transform="translate(44, 72)">
    <rect x="0" y="0" width="28" height="28" fill="none" stroke="{accent}" stroke-width="1.4"/>
    <rect x="3" y="3" width="22" height="22" fill="none" stroke="{accent}" stroke-width="0.6" opacity="0.75"/>
    <text x="14" y="19.5" text-anchor="middle" fill="{accent}" font-family="{FONT_JP}" font-size="15" font-weight="600">機</text>
    <text x="40" y="18" fill="{accent}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" letter-spacing="1.8">AUTOMATED DISPATCH · @TEDERBY</text>
  </g>

  <!-- Display title & subtitle -->
  <text x="44" y="158" fill="{ink}" font-family="{FONT_SERIF}" font-size="50" font-weight="400" letter-spacing="-0.6">Tederbot</text>
  <text x="44" y="192" fill="{ink_muted}" font-family="{FONT_SERIF}" font-style="italic" font-size="16">Automated coding, maintenance, and pull-request dispatch.</text>

  <!-- Right vertical Obi strip (発送記録) -->
  <g transform="translate(774, 44)">
    <rect x="0" y="0" width="70" height="184" fill="{obi_bg}"/>
    <rect x="0" y="0" width="70" height="3" fill="{accent}"/>
    <rect x="5.5" y="8.5" width="59" height="169" fill="none" stroke="{obi_inner}" stroke-width="0.75"/>
    <text x="35" y="42" text-anchor="middle" fill="{obi_ink}" font-family="{FONT_JP}" font-size="18">発</text>
    <text x="35" y="68" text-anchor="middle" fill="{obi_ink}" font-family="{FONT_JP}" font-size="18">送</text>
    <text x="35" y="94" text-anchor="middle" fill="{obi_ink}" font-family="{FONT_JP}" font-size="18">記</text>
    <text x="35" y="120" text-anchor="middle" fill="{obi_ink}" font-family="{FONT_JP}" font-size="18">録</text>
    <text x="35" y="162" text-anchor="middle" fill="{obi_muted}" font-family="{FONT_MONO}" font-size="8.5" letter-spacing="0.8">BOT · 01</text>
  </g>

  <!-- Masthead closing rule -->
  <line x1="44" y1="228" x2="856" y2="228" stroke="{rule_strong}" stroke-width="1.2"/>

  <!-- ZONE 2: TELEMETRY SPEC STRIP (4 hairline columns, zero bento boxes) -->
  <g>
    <!-- Column 1: Pull Requests -->
    <text x="44" y="250" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.4">PULL REQUESTS</text>
    <text x="44" y="286" fill="{ink}" font-family="{FONT_SERIF}" font-size="30" font-weight="400">{total_prs_fmt}</text>
    <text x="44" y="308" fill="{ink_muted}" font-family="{FONT_MONO}" font-size="10.5">{html.escape(pr_sub)}</text>

    <line x1="247" y1="244" x2="247" y2="310" stroke="{rule}" stroke-width="1"/>

    <!-- Column 2: Merge Rate -->
    <text x="265" y="250" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.4">MERGE RATE</text>
    <text x="265" y="286" fill="{ink}" font-family="{FONT_SERIF}" font-size="30" font-weight="400">{html.escape(merge_val)}</text>
    <text x="265" y="308" fill="{ink_muted}" font-family="{FONT_MONO}" font-size="10.5">{html.escape(merge_sub)}</text>

    <line x1="450" y1="244" x2="450" y2="310" stroke="{rule}" stroke-width="1"/>

    <!-- Column 3: Workspaces -->
    <text x="468" y="250" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.4">WORKSPACES</text>
    <text x="468" y="286" fill="{ink}" font-family="{FONT_SERIF}" font-size="30" font-weight="400">{public_repos_fmt}</text>
    <text x="468" y="308" fill="{ink_muted}" font-family="{FONT_MONO}" font-size="10.5">fork &amp; PR repos</text>

    <line x1="653" y1="244" x2="653" y2="310" stroke="{rule}" stroke-width="1"/>

    <!-- Column 4: Active Age -->
    <text x="671" y="250" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.4">ACTIVE AGE</text>
    <text x="671" y="286" fill="{ink}" font-family="{FONT_SERIF}" font-size="30" font-weight="400">{days_active}d</text>
    <text x="671" y="308" fill="{ink_muted}" font-family="{FONT_MONO}" font-size="10.5">since {created_date_esc}</text>
  </g>

  <line x1="44" y1="{log_header_y}" x2="856" y2="{log_header_y}" stroke="{rule}" stroke-width="1"/>

  <!-- ZONE 3: DISPATCH LOG -->
  <text x="44" y="350" fill="{accent}" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="1.8">DISPATCH LOG</text>
  <text x="150" y="350" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.2">·  RECENT PUBLIC ACTIVITY</text>
  <text x="856" y="350" text-anchor="end" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.2">{html.escape(entries_count_fmt)}</text>
  <line x1="44" y1="{log_start_y}" x2="856" y2="{log_start_y}" stroke="{rule}" stroke-width="1"/>

{rows_svg}

  <!-- ZONE 4: COLOPHON FOOTER -->
  <line x1="44" y1="{footer_rule_y}" x2="856" y2="{footer_rule_y}" stroke="{rule_strong}" stroke-width="1.2"/>
  <text x="44" y="{footer_text_y}" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.0">FLOW: FORK → BRANCH → PR   ·   SINCE {created_upper}   ·   SYNCED {sync_upper}</text>
  <text x="856" y="{footer_text_y}" text-anchor="end" fill="{ink_faint}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.2">ARCHIVAL DISPATCH EDITION</text>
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
    """Query GitHub API and write unified dark/light Archival Dispatch Sheet SVGs."""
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
                "time": parse_iso_wib(item["created_at"]).strftime("%b %d · %H:%M WIB").upper(),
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
        dispatch_svg = render_dispatch_svg(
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
            created_label=created_label,
            last_sync=last_sync,
            entries=recent_entries,
        )
        changed |= write_if_changed(assets_dir / f"dispatch-{theme}.svg", dispatch_svg)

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
