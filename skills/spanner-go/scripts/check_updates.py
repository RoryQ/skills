#!/usr/bin/env python3
"""Check for Cloud Spanner doc/release updates newer than references/sources.md.

Uses only the Python 3 standard library. Intended to be run from a
network-enabled environment (e.g., GitHub Actions or a maintainer workstation),
not behind a locked-down corporate firewall.

Exit codes:
  0: Completed (check stdout or --output-file; use --fail-on-updates to return 2 if updates exist)
  1: Error reading sources.md or fetching upstream feeds
  2: Updates found (only when --fail-on-updates is passed)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

SPANNER_FEED_URL = "https://cloud.google.com/feeds/spanner-release-notes.xml"
GITHUB_RELEASES_URL = (
    "https://api.github.com/repos/googleapis/google-cloud-go/releases?per_page=100"
)
DEFAULT_SOURCES_PATH = Path(__file__).resolve().parent.parent / "references" / "sources.md"
USER_AGENT = "spanner-go-skill-update-checker/1.0"


def parse_last_verified(sources_path: Path) -> dt.date:
    text = sources_path.read_text(encoding="utf-8")
    match = re.search(r"\*\*Last Verified\*\*:\s*`(\d{4}-\d{2}-\d{2})`", text)
    if not match:
        raise ValueError(f"Could not find '**Last Verified**: `YYYY-MM-DD`' in {sources_path}")
    return dt.date.fromisoformat(match.group(1))


def fetch_bytes(url: str, headers: dict[str, str] | None = None) -> bytes:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def fetch_spanner_release_notes(since: dt.date) -> list[dict[str, str]]:
    raw = fetch_bytes(SPANNER_FEED_URL)
    root = ET.fromstring(raw)
    ns = {"atom": "http://www.w3.org/2005/Atom"}

    updates: list[dict[str, str]] = []
    for entry in root.findall("atom:entry", ns):
        updated_el = entry.find("atom:updated", ns)
        title_el = entry.find("atom:title", ns)
        link_el = entry.find("atom:link", ns)
        if updated_el is None or not updated_el.text:
            continue
        entry_date = dt.date.fromisoformat(updated_el.text[:10])
        if entry_date > since:
            title = (title_el.text or "Spanner release note").strip() if title_el is not None else "Spanner release note"
            href = link_el.attrib.get("href", "https://cloud.google.com/spanner/docs/release-notes") if link_el is not None else ""
            updates.append({"date": entry_date.isoformat(), "title": title, "url": href})
    return updates


def fetch_go_client_releases(since: dt.date) -> list[dict[str, str]]:
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    raw = fetch_bytes(GITHUB_RELEASES_URL, headers=headers)
    releases = json.loads(raw.decode("utf-8"))

    updates: list[dict[str, str]] = []
    for rel in releases:
        tag = rel.get("tag_name", "")
        if not tag.startswith("spanner/v"):
            continue
        published = rel.get("published_at") or rel.get("created_at") or ""
        if len(published) < 10:
            continue
        rel_date = dt.date.fromisoformat(published[:10])
        if rel_date > since:
            updates.append(
                {
                    "date": rel_date.isoformat(),
                    "tag": tag,
                    "url": rel.get("html_url", ""),
                }
            )
    return updates


def render_markdown(
    since: dt.date,
    doc_updates: list[dict[str, str]],
    go_releases: list[dict[str, str]],
) -> str:
    lines = [
        f"## Spanner Skill Update Check (since `{since.isoformat()}`)",
        "",
    ]
    if not doc_updates and not go_releases:
        lines.append("No new Cloud Spanner release notes or `cloud.google.com/go/spanner` releases found.")
        return "\n".join(lines) + "\n"

    if doc_updates:
        lines.append(f"### Cloud Spanner Release Notes ({len(doc_updates)} new)")
        for item in doc_updates:
            lines.append(f"- `{item['date']}` — [{item['title']}]({item['url']})")
        lines.append("")

    if go_releases:
        lines.append(f"### `cloud.google.com/go/spanner` Releases ({len(go_releases)} new)")
        for item in go_releases:
            lines.append(f"- `{item['date']}` — [{item['tag']}]({item['url']})")
        lines.append("")

    lines.extend(
        [
            "### Next Steps",
            "1. Review the items above for new best practices, changed defaults, or deprecations.",
            "2. Update the relevant files in `skills/spanner-go/references/` (and `SKILL.md` if needed).",
            "3. Update `**Last Verified**` in `skills/spanner-go/references/sources.md`.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sources",
        type=Path,
        default=DEFAULT_SOURCES_PATH,
        help="Path to references/sources.md",
    )
    parser.add_argument(
        "--since",
        type=str,
        default=None,
        help="Override Last Verified date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--output-file",
        type=Path,
        default=None,
        help="Optional file path to write the Markdown report",
    )
    parser.add_argument(
        "--fail-on-updates",
        action="store_true",
        help="Exit with code 2 when updates are found",
    )
    args = parser.parse_args()

    try:
        since = dt.date.fromisoformat(args.since) if args.since else parse_last_verified(args.sources)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    try:
        doc_updates = fetch_spanner_release_notes(since)
        go_releases = fetch_go_client_releases(since)
    except (urllib.error.URLError, TimeoutError, ET.ParseError, json.JSONDecodeError) as exc:
        print(f"error fetching upstream feeds: {exc}", file=sys.stderr)
        return 1

    report = render_markdown(since, doc_updates, go_releases)
    if args.output_file:
        args.output_file.write_text(report, encoding="utf-8")
    else:
        print(report)

    has_updates = bool(doc_updates or go_releases)
    if has_updates and args.fail_on_updates:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
