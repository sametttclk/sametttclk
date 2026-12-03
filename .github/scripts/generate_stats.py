#!/usr/bin/env python3
"""
Generate static Tokyo Night themed GitHub Stats & Top Languages SVGs.
Uses GitHub GraphQL API when a token is provided (e.g. GitHub Actions),
and falls back to GitHub REST API when running locally without a token.
Zero external dependencies (Python 3 standard library only).
"""

import collections
import datetime
import html
import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

USERNAME = os.environ.get("GITHUB_USERNAME", "sametttclk")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "assets")

# Tokyo Night palette (aligned with github-readme-streak-stats theme=tokyonight)
BG_COLOR = "#1a1b27"
TITLE_COLOR = "#70a5fd"
ICON_COLOR = "#bf91f3"
TEXT_COLOR = "#38bdae"
VALUE_COLOR = "#c0caf5"
MUTED_COLOR = "#7aa2f7"
TRACK_COLOR = "#292e42"
BORDER_COLOR = "#292e42"

LANG_COLORS = {
    "Python": "#3572A5",
    "Java": "#b07219",
    "C++": "#f34b7d",
    "C": "#555555",
    "C#": "#178600",
    "HTML": "#e34c26",
    "CSS": "#563d7c",
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "Jupyter Notebook": "#DA5B0B",
    "Dockerfile": "#384d54",
    "Shell": "#89e051",
    "MATLAB": "#e16737",
    "Go": "#00ADD8",
    "Rust": "#dea584",
    "Kotlin": "#A97BFF",
    "SQL": "#e38c00",
    "PLpgSQL": "#336790",
    "TSQL": "#e38c00",
    "Makefile": "#427819",
    "CMake": "#DA3434",
    "PowerShell": "#012456",
    "YAML": "#cb171e",
}


def api_request(url: str, data: bytes | None = None, extra_headers: dict | None = None):
    headers = {
        "User-Agent": f"{USERNAME}-profile-stats-generator",
        "Accept": "application/vnd.github+json",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_via_graphql() -> dict:
    query = """
    query($login: String!) {
      user(login: $login) {
        name
        login
        followers { totalCount }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, orderBy: {field: UPDATED_AT, direction: DESC}) {
          totalCount
          nodes {
            name
            stargazerCount
            forkCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node {
                  name
                  color
                }
              }
            }
          }
        }
        pullRequests(first: 1) { totalCount }
        issues(first: 1) { totalCount }
        repositoriesContributedTo(first: 1, contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) {
          totalCount
        }
        contributionsCollection {
          totalCommitContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": USERNAME}}).encode("utf-8")
    res = api_request(
        "https://api.github.com/graphql",
        data=payload,
        extra_headers={"Content-Type": "application/json"},
    )
    if "errors" in res and not res.get("data"):
        raise RuntimeError(f"GraphQL error: {res['errors']}")

    user = res["data"]["user"]
    repos = user["repositories"]["nodes"]

    total_stars = sum(r["stargazerCount"] for r in repos)
    total_forks = sum(r["forkCount"] for r in repos)
    total_repos = user["repositories"]["totalCount"]
    contrib = user["contributionsCollection"]
    total_commits = (
        contrib["totalCommitContributions"] + contrib["restrictedContributionsCount"]
    )
    total_contributions = contrib["contributionCalendar"]["totalContributions"]
    total_prs = user["pullRequests"]["totalCount"]
    total_issues = user["issues"]["totalCount"]
    contributed_to = user["repositoriesContributedTo"]["totalCount"]

    lang_bytes = collections.Counter()
    lang_colors = dict(LANG_COLORS)
    for r in repos:
        for edge in r["languages"]["edges"]:
            name = edge["node"]["name"]
            size = edge["size"]
            color = edge["node"].get("color")
            lang_bytes[name] += size
            if color and name not in lang_colors:
                lang_colors[name] = color

    return {
        "name": user.get("name") or user["login"],
        "login": user["login"],
        "total_repos": total_repos,
        "total_stars": total_stars,
        "total_forks": total_forks,
        "total_commits": max(total_commits, total_contributions),
        "total_prs": total_prs,
        "total_issues": total_issues,
        "contributed_to": max(contributed_to, total_repos),
        "followers": user["followers"]["totalCount"],
        "languages": lang_bytes,
        "lang_colors": lang_colors,
    }


def fetch_via_rest() -> dict:
    user = api_request(f"https://api.github.com/users/{USERNAME}")
    repos = api_request(
        f"https://api.github.com/users/{USERNAME}/repos?per_page=100&type=owner&sort=updated"
    )
    owned_repos = [r for r in repos if not r.get("fork")]

    total_stars = sum(r.get("stargazers_count", 0) for r in owned_repos)
    total_forks = sum(r.get("forks_count", 0) for r in owned_repos)
    total_repos = user.get("public_repos", len(owned_repos))

    lang_bytes = collections.Counter()
    for r in owned_repos:
        try:
            ldata = api_request(r["languages_url"])
            for k, v in ldata.items():
                lang_bytes[k] += v
        except Exception:
            if r.get("language"):
                lang_bytes[r["language"]] += 1

    def search_count(q: str, extra_accept: str | None = None) -> int:
        try:
            encoded = urllib.parse.quote(q)
            hdrs = {"Accept": extra_accept} if extra_accept else None
            res = api_request(
                f"https://api.github.com/search/issues?q={encoded}&per_page=1",
                extra_headers=hdrs,
            )
            return int(res.get("total_count", 0))
        except Exception:
            return 0

    def commit_search_count() -> int:
        try:
            encoded = urllib.parse.quote(f"author:{USERNAME}")
            res = api_request(
                f"https://api.github.com/search/commits?q={encoded}&per_page=1",
                extra_headers={"Accept": "application/vnd.github.cloak-preview+json"},
            )
            return int(res.get("total_count", 0))
        except Exception:
            return 0

    total_prs = search_count(f"author:{USERNAME} type:pr")
    total_issues = search_count(f"author:{USERNAME} type:issue")
    total_commits = commit_search_count()

    return {
        "name": user.get("name") or USERNAME,
        "login": USERNAME,
        "total_repos": total_repos,
        "total_stars": total_stars,
        "total_forks": total_forks,
        "total_commits": total_commits,
        "total_prs": total_prs,
        "total_issues": total_issues,
        "contributed_to": len(owned_repos),
        "followers": user.get("followers", 0),
        "languages": lang_bytes,
        "lang_colors": dict(LANG_COLORS),
    }


def compute_rank(stats: dict) -> tuple[str, float]:
    """Compute a clean activity rank and progress percentage (0..100)."""
    score = (
        stats["total_commits"] * 2.0
        + stats["total_repos"] * 8.0
        + stats["total_stars"] * 6.0
        + stats["total_prs"] * 5.0
        + stats["total_issues"] * 2.0
        + stats["followers"] * 3.0
    )
    if score >= 800:
        return "S+", 95.0
    if score >= 500:
        return "A+", 88.0
    if score >= 250:
        return "A", 80.0
    if score >= 120:
        return "A-", 72.0
    if score >= 60:
        return "B+", 64.0
    return "B", 55.0


def format_num(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n / 1_000:.1f}k"
    return f"{n:,}"


def build_stats_svg(stats: dict) -> str:
    width, height = 450, 195
    rank_label, rank_pct = compute_rank(stats)
    radius = 40
    circumference = 2 * math.pi * radius
    dash_offset = circumference * (1.0 - rank_pct / 100.0)
    updated = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    rows = [
        (
            "Total Repositories:",
            format_num(stats["total_repos"]),
            '<path fill-rule="evenodd" d="M2 2.5A2.5 2.5 0 014.5 0h8.75a.75.75 0 01.75.75v12.5a.75.75 0 01-.75.75h-2.5a.75.75 0 110-1.5h1.75v-2h-8a1 1 0 00-.714 1.7.75.75 0 01-1.072 1.05A2.495 2.495 0 012 11.5v-9zm10.5-1V9h-8c-.356 0-.694.074-1 .208V2.5a1 1 0 011-1h8zM5 12.25v3.25a.25.25 0 00.4.2l1.45-1.087a.25.25 0 01.3 0L8.6 15.7a.25.25 0 00.4-.2v-3.25a.25.25 0 00-.25-.25h-3.5a.25.25 0 00-.25.25z"/>',
        ),
        (
            "Total Commits:",
            format_num(stats["total_commits"]),
            '<path fill-rule="evenodd" d="M1.643 3.143L.427 1.927A.25.25 0 000 2.104V5.75c0 .138.112.25.25.25h3.646a.25.25 0 00.177-.427L2.715 4.215a6.5 6.5 0 11-1.18 4.458.75.75 0 10-1.493.154 8.001 8.001 0 101.6-5.684zM7.75 4a.75.75 0 01.75.75v2.992l2.028.812a.75.75 0 01-.557 1.392l-2.5-1A.75.75 0 017 8.25v-3.5A.75.75 0 017.75 4z"/>',
        ),
        (
            "Total Stars Earned:",
            format_num(stats["total_stars"]),
            '<path fill-rule="evenodd" d="M8 .25a.75.75 0 01.673.418l1.882 3.815 4.21.612a.75.75 0 01.416 1.279l-3.046 2.97.719 4.192a.75.75 0 01-1.088.791L8 12.347l-3.766 1.98a.75.75 0 01-1.088-.79l.72-4.194L.818 6.374a.75.75 0 01.416-1.28l4.21-.611L7.327.668A.75.75 0 018 .25z"/>',
        ),
        (
            "Total PRs:",
            format_num(stats["total_prs"]),
            '<path fill-rule="evenodd" d="M7.177 3.073L9.573.677A.25.25 0 0110 .854v4.792a.25.25 0 01-.427.177L7.177 3.427a.25.25 0 010-.354zM3.75 2.5a.75.75 0 100 1.5.75.75 0 000-1.5zm-2.25.75a2.25 2.25 0 113 2.122v5.256a2.251 2.251 0 11-1.5 0V5.372A2.25 2.25 0 011.5 3.25zM11 2.5h-1V4h1a1 1 0 011 1v5.628a2.251 2.251 0 101.5 0V5A2.5 2.5 0 0011 2.5zm1 10.25a.75.75 0 111.5 0 .75.75 0 01-1.5 0zM3.75 12a.75.75 0 100 1.5.75.75 0 000-1.5z"/>',
        ),
        (
            "Total Issues:",
            format_num(stats["total_issues"]),
            '<path fill-rule="evenodd" d="M8 1.5a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM0 8a8 8 0 1116 0A8 8 0 010 8zm9 3a1 1 0 11-2 0 1 1 0 012 0zm-.25-6.25a.75.75 0 00-1.5 0v3.5a.75.75 0 001.5 0v-3.5z"/>',
        ),
    ]

    rows_svg = []
    for idx, (label, val, icon_path) in enumerate(rows):
        y = 58 + idx * 25
        rows_svg.append(
            f'''    <g transform="translate(25, {y})">
      <svg class="icon" viewBox="0 0 16 16" width="16" height="16" y="-12">{icon_path}</svg>
      <text class="stat-label" x="25" y="0">{html.escape(label)}</text>
      <text class="stat-value" x="240" y="0" text-anchor="end">{html.escape(val)}</text>
    </g>'''
        )

    title_text = html.escape(f"{stats['login']}'s GitHub Stats")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" role="img" aria-labelledby="title-stats desc-stats">
  <title id="title-stats">{title_text}</title>
  <desc id="desc-stats">GitHub profile statistics for {html.escape(stats['login'])}, updated {updated}</desc>
  <style>
    .header {{ font: 600 18px 'Segoe UI', Ubuntu, Sans-Serif; fill: {TITLE_COLOR}; }}
    .stat-label {{ font: 600 13.5px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: {TEXT_COLOR}; }}
    .stat-value {{ font: 700 14px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: {VALUE_COLOR}; }}
    .rank-text {{ font: 800 24px 'Segoe UI', Ubuntu, Sans-Serif; fill: {VALUE_COLOR}; }}
    .footer {{ font: 400 10px 'Segoe UI', Ubuntu, Sans-Serif; fill: #565f89; }}
    .icon {{ fill: {ICON_COLOR}; }}
  </style>
  <rect x="0.5" y="0.5" rx="6" width="{width - 1}" height="{height - 1}" fill="{BG_COLOR}" stroke="{BORDER_COLOR}" stroke-opacity="0.6"/>
  <text x="25" y="34" class="header">{title_text}</text>
{chr(10).join(rows_svg)}
  <g transform="translate(362, 102)">
    <circle cx="0" cy="0" r="{radius}" stroke="{TRACK_COLOR}" stroke-width="6" fill="none"/>
    <circle cx="0" cy="0" r="{radius}" stroke="{TITLE_COLOR}" stroke-width="6" fill="none"
            stroke-linecap="round"
            stroke-dasharray="{circumference:.2f}"
            stroke-dashoffset="{dash_offset:.2f}"
            transform="rotate(-90)"/>
    <text x="0" y="8" text-anchor="middle" class="rank-text">{html.escape(rank_label)}</text>
  </g>
  <text x="{width - 18}" y="{height - 12}" text-anchor="end" class="footer">Updated {updated}</text>
</svg>
'''


def build_langs_svg(stats: dict) -> str:
    width = 450
    langs = stats["languages"]
    lang_colors = stats["lang_colors"]

    top_langs = langs.most_common(8)
    total_bytes = sum(size for _, size in top_langs) or 1
    items = [
        (name, size, (size / total_bytes) * 100.0, lang_colors.get(name, MUTED_COLOR))
        for name, size in top_langs
    ]

    rows_count = math.ceil(len(items) / 2) if items else 1
    height = 96 + rows_count * 24 + 16
    bar_x = 25
    bar_y = 52
    bar_w = width - 50
    bar_h = 10

    bar_segments = []
    curr_x = 0.0
    for name, _, pct, color in items:
        seg_w = (pct / 100.0) * bar_w
        bar_segments.append(
            f'      <rect x="{curr_x:.2f}" y="0" width="{max(seg_w, 1.5):.2f}" height="{bar_h}" fill="{color}"><title>{html.escape(name)}: {pct:.1f}%</title></rect>'
        )
        curr_x += seg_w

    legend_items = []
    for idx, (name, _, pct, color) in enumerate(items):
        col = idx % 2
        row = idx // 2
        lx = 25 + col * 210
        ly = 88 + row * 24
        display_name = name if len(name) <= 18 else name[:16] + "…"
        legend_items.append(
            f'''    <g transform="translate({lx}, {ly})">
      <circle cx="5" cy="-4" r="5" fill="{color}"/>
      <text x="16" y="0" class="lang-name">{html.escape(display_name)}</text>
      <text x="190" y="0" text-anchor="end" class="lang-pct">{pct:.1f}%</text>
    </g>'''
        )

    if not items:
        legend_items.append(
            '    <text x="25" y="92" class="lang-name">No language data available yet</text>'
        )

    updated = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" role="img" aria-labelledby="title-langs desc-langs">
  <title id="title-langs">Most Used Languages</title>
  <desc id="desc-langs">Top programming languages across {html.escape(stats['login'])} repositories, updated {updated}</desc>
  <style>
    .header {{ font: 600 18px 'Segoe UI', Ubuntu, Sans-Serif; fill: {TITLE_COLOR}; }}
    .lang-name {{ font: 500 12.5px 'Segoe UI', Ubuntu, Sans-Serif; fill: {VALUE_COLOR}; }}
    .lang-pct {{ font: 600 12px 'Segoe UI', Ubuntu, Sans-Serif; fill: {TEXT_COLOR}; }}
    .footer {{ font: 400 10px 'Segoe UI', Ubuntu, Sans-Serif; fill: #565f89; }}
  </style>
  <defs>
    <clipPath id="lang-bar-clip">
      <rect x="0" y="0" width="{bar_w}" height="{bar_h}" rx="5" ry="5"/>
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" rx="6" width="{width - 1}" height="{height - 1}" fill="{BG_COLOR}" stroke="{BORDER_COLOR}" stroke-opacity="0.6"/>
  <text x="25" y="34" class="header">Most Used Languages</text>
  <g transform="translate({bar_x}, {bar_y})">
    <rect x="0" y="0" width="{bar_w}" height="{bar_h}" rx="5" fill="{TRACK_COLOR}"/>
    <g clip-path="url(#lang-bar-clip)">
{chr(10).join(bar_segments)}
    </g>
  </g>
{chr(10).join(legend_items)}
  <text x="{width - 18}" y="{height - 10}" text-anchor="end" class="footer">Updated {updated}</text>
</svg>
'''


def main() -> int:
    stats = None
    if TOKEN:
        try:
            stats = fetch_via_graphql()
            print(f"Fetched stats for {USERNAME} via GitHub GraphQL API.")
        except Exception as exc:
            print(f"GraphQL fetch failed ({exc}); falling back to REST API.", file=sys.stderr)

    if stats is None:
        stats = fetch_via_rest()
        print(f"Fetched stats for {USERNAME} via GitHub REST API.")

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    stats_path = os.path.join(OUTPUT_DIR, "stats.svg")
    langs_path = os.path.join(OUTPUT_DIR, "langs.svg")

    with open(stats_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(build_stats_svg(stats))
    with open(langs_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(build_langs_svg(stats))

    print(
        f"Generated {stats_path} and {langs_path} "
        f"(repos={stats['total_repos']}, commits={stats['total_commits']}, "
        f"stars={stats['total_stars']}, langs={len(stats['languages'])})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
