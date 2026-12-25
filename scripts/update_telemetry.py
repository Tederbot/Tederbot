#!/usr/bin/env python3
"""Fetch public GitHub telemetry for Tederbot and update README.md in place."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API_BASE = "https://api.github.com"
WIB = timezone(timedelta(hours=7))
START_MARKER = "<!-- BOT-TELEMETRY:START -->"
END_MARKER = "<!-- BOT-TELEMETRY:END -->"
USER_AGENT = "Tederbot-Telemetry-Sync/1.0 (+https://github.com/Tederbot/Tederbot)"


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


def escape_md(text: str) -> str:
    """Escape pipe characters and collapse newlines for Markdown tables."""
    return " ".join(text.replace("|", "\\|").splitlines()).strip()


def truncate(text: str, max_len: int = 58) -> str:
    text = escape_md(text)
    return text if len(text) <= max_len else text[: max_len - 1].rstrip() + "…"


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


def format_event_row(event: dict) -> str:
    """Format a public GitHub event into a telemetry table row."""
    etype = event.get("type", "Event").replace("Event", "")
    repo = event.get("repo", {}).get("name", "unknown/repo")
    created_wib = parse_iso_wib(event["created_at"]).strftime("%Y-%m-%d %H:%M WIB")
    payload = event.get("payload", {})

    detail = etype
    if etype == "Push":
        commits = len(payload.get("commits", []))
        branch = str(payload.get("ref", "")).replace("refs/heads/", "")
        detail = f"Pushed {commits} commit(s) to `{branch}`" if commits else f"Pushed to `{branch}`"
    elif etype == "Create":
        ref_type = payload.get("ref_type", "ref")
        ref = payload.get("ref") or repo
        detail = f"Created {ref_type} `{ref}`"
    elif etype == "Fork":
        detail = "Forked repository"
    elif etype == "Issues":
        action = payload.get("action", "updated")
        num = payload.get("issue", {}).get("number", "")
        detail = f"Issue #{num} {action}"
    elif etype == "PullRequest":
        action = payload.get("action", "updated")
        num = payload.get("pull_request", {}).get("number", "")
        detail = f"PR #{num} {action}"

    repo_link = f"[{repo}](https://github.com/{repo})"
    return f"| `⚡ {etype}` | {repo_link} | {truncate(detail)} | `{created_wib}` |"


def build_telemetry_markdown(username: str, token: str | None) -> str:
    """Query GitHub API and build the Markdown block for README.md."""
    now_wib = datetime.now(WIB)
    user = github_get(f"/users/{username}", token)
    if not isinstance(user, dict):
        raise RuntimeError("Unexpected response from /users endpoint")

    created_at = parse_iso_wib(user["created_at"])
    days_active = max(0, (now_wib.date() - created_at.date()).days)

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
    if decided_prs > 0:
        survival_rate = f"**{(merged_prs / decided_prs) * 100:.1f}%** ({merged_prs}/{decided_prs} decided)"
    elif open_prs > 0:
        survival_rate = f"**Pending** ({open_prs} open, 0 decided)"
    else:
        survival_rate = "**N/A** (awaiting first sacrifice)"

    recent_rows: list[str] = []
    for item in pr_items[:5]:
        state = item.get("state")
        merged_at = item.get("pull_request", {}).get("merged_at")
        if state == "open":
            status = "`🟢 Open`"
        elif merged_at:
            status = "`🟣 Merged`"
        else:
            status = "`🔴 Closed`"

        repo_name = item.get("repository_url", "").split("/repos/")[-1]
        number = item.get("number", "?")
        url = item.get("html_url", f"https://github.com/{repo_name}")
        title = truncate(item.get("title", "Untitled PR"))
        created_str = parse_iso_wib(item["created_at"]).strftime("%Y-%m-%d %H:%M WIB")
        recent_rows.append(
            f"| {status} | [{repo_name}#{number}]({url}) | {title} | `{created_str}` |"
        )

    if len(recent_rows) < 5:
        events = github_get(f"/users/{username}/events/public?per_page=15", token)
        if isinstance(events, list):
            for ev in events:
                if len(recent_rows) >= 5:
                    break
                if ev.get("type") == "PullRequestEvent" and pr_items:
                    continue
                recent_rows.append(format_event_row(ev))

    if not recent_rows:
        recent_rows.append(
            "| `⏳ Idle` | `Tederbot/Tederbot` | Standing by for `@Tederby`'s next risky refactor | `—` |"
        )

    last_sync = now_wib.strftime("%Y-%m-%d %H:%M WIB")
    created_date = created_at.strftime("%Y-%m-%d")

    lines = [
        "### 📊 Live PR & Survival Telemetry",
        "",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| **Total PRs Opened** | `{total_prs}` (`🟢 {open_prs} Open` · `🟣 {merged_prs} Merged` · `🔴 {rejected_prs} Closed/Rejected`) |",
        f"| **PR Survival Rate** | {survival_rate} |",
        f"| **Bot Uptime (Days Active)** | `{days_active} days` (online since `{created_date}`) |",
        f"| **Last Telemetry Sync** | `{last_sync}` |",
        "",
        "### 🧾 Latest 5 PRs / Public Activity",
        "",
        "| Status | Target | Summary | Timestamp (WIB) |",
        "| :--- | :--- | :--- | :--- |",
        *recent_rows,
    ]
    return "\n".join(lines)


def update_readme(readme_path: Path, telemetry_md: str) -> bool:
    """Replace content between START_MARKER and END_MARKER in README.md."""
    content = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"({re.escape(START_MARKER)})(.*?)({re.escape(END_MARKER)})",
        flags=re.DOTALL,
    )
    if not pattern.search(content):
        raise RuntimeError(
            f"Telemetry markers ({START_MARKER} ... {END_MARKER}) not found in {readme_path}"
        )

    replacement = f"{START_MARKER}\n{telemetry_md}\n{END_MARKER}"
    updated = pattern.sub(lambda _: replacement, content, count=1)

    if updated == content:
        return False

    readme_path.write_text(updated, encoding="utf-8")
    return True


def main() -> int:
    username = os.environ.get("BOT_USERNAME", "Tederbot").strip() or "Tederbot"
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo_root = Path(__file__).resolve().parent.parent
    readme_path = repo_root / "README.md"

    telemetry_md = build_telemetry_markdown(username, token)
    changed = update_readme(readme_path, telemetry_md)
    print(f"Telemetry synced for @{username} (README updated: {changed})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
