#!/usr/bin/env python3
"""Generate donut/pie charts (SVG) of languages by repo and by commit.

Read-only against GitHub. Uses the user's owned, non-fork repositories
(private included):
  - by repo   : count of repos per primary language
  - by commit : authored commits per language (attributed to repo's language)

Unlike the official card, nothing is cut to the top 5, so smaller languages
such as Rust still get a slice.
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT_REPO = os.environ.get("LANG_PIE_OUT") or os.path.join(ROOT, "assets", "languages-pie.svg")
OUT_COMMIT = os.environ.get("LANG_COMMIT_PIE_OUT") or os.path.join(
    ROOT, "assets", "languages-commit-pie.svg"
)

TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
USERNAME = os.environ.get("GITHUB_USERNAME") or ""

LANG_COLORS = {
    "Python": "#3572A5",
    "HTML": "#e34c26",
    "Jupyter Notebook": "#DA5B0B",
    "TypeScript": "#3178c6",
    "Go": "#00ADD8",
    "JavaScript": "#f1e05a",
    "Rust": "#dea584",
    "CSS": "#563d7c",
    "PHP": "#4F5D95",
    "Blade": "#f7523f",
    "Dockerfile": "#384d54",
    "Shell": "#89e051",
    "C": "#555555",
    "C++": "#f34b7d",
    "C#": "#178600",
    "Java": "#b07219",
    "Ruby": "#701516",
    "Kotlin": "#A97BFF",
    "Swift": "#F05138",
    "Dart": "#00B4AB",
    "Vue": "#41b883",
    "SCSS": "#c6538c",
    "Makefile": "#427819",
    "PowerShell": "#012456",
    "Lua": "#000080",
    "R": "#198CE7",
    "Scala": "#c22d40",
    "Haskell": "#5e5086",
    "Elixir": "#6e4a7e",
    "Clojure": "#db5855",
    "Zig": "#ec915c",
    "Assembly": "#6E4C13",
    "Objective-C": "#438eff",
    "Nix": "#7e7eff",
    "SQL": "#e38c00",
    "HCL": "#844FBA",
    "Svelte": "#ff3e00",
    "Astro": "#ff5a03",
}
FALLBACK = [
    "#36BCF7",
    "#FF6B6B",
    "#FFD93D",
    "#6BCB77",
    "#9D4EDD",
    "#F72585",
    "#4CC9F0",
    "#FF9F1C",
    "#2EC4B6",
    "#B5179E",
]


def request(url):
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "language-pie",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def login():
    global USERNAME
    if not USERNAME:
        USERNAME = request(f"{API}/user")["login"]
    return USERNAME


def owned_repos():
    repos = []
    page = 1
    while True:
        batch = request(
            f"{API}/user/repos?affiliation=owner&per_page=100&page={page}"
            f"&sort=pushed&direction=desc"
        )
        if not isinstance(batch, list) or not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return [r for r in repos if not r.get("fork")]


def authored_commits(full_name):
    total = 0
    page = 1
    while True:
        try:
            batch = request(
                f"{API}/repos/{full_name}/commits"
                f"?author={urllib.parse.quote(USERNAME)}&per_page=100&page={page}"
            )
        except urllib.error.HTTPError as err:
            if err.code in (404, 409, 451):
                break
            print(f"warn: commits {full_name}: {err}")
            break
        if not isinstance(batch, list) or not batch:
            break
        total += len(batch)
        if len(batch) < 100:
            break
        page += 1
    return total


def color_for(name, index):
    return LANG_COLORS.get(name, FALLBACK[index % len(FALLBACK)])


def esc(text):
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render(counts, title, unit):
    items = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
    total = sum(counts.values()) or 1

    rows = len(items) or 1
    cols = 2 if rows > 7 else 1
    per_col = (rows + cols - 1) // cols

    width = 500
    row_h = 18
    legend_top = 78
    height = max(230, legend_top + per_col * row_h + 18)

    cx = 112
    cy = 70 + (height - 70 - 16) / 2
    outer, inner = 62, 40
    radius = (outer + inner) / 2
    circ = 2 * 3.141592653589793 * radius

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">',
        "<style>"
        ".t{fill:#70a5fd;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "font-size:18px;font-weight:700}"
        ".s{fill:#9aa5ce;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "font-size:11px}"
        ".l{fill:#c0caf5;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "font-size:11.5px}"
        ".c{fill:#c0caf5;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "font-size:20px;font-weight:700}"
        ".cs{fill:#9aa5ce;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "font-size:10px}"
        "</style>",
        f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="10" fill="#1a1b26"/>',
        f'<text class="t" x="24" y="34">{esc(title)}</text>',
        f'<text class="s" x="24" y="52">{total} {esc(unit)} · by primary language</text>',
        f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="#24283b" '
        f'stroke-width="{outer - inner}"/>',
    ]

    offset = 0.0
    for index, (name, count) in enumerate(items):
        seg = count / total * circ
        color = color_for(name, index)
        parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="{color}" '
            f'stroke-width="{outer - inner}" stroke-dasharray="{seg:.3f} {circ - seg:.3f}" '
            f'stroke-dashoffset="{-offset:.3f}" transform="rotate(-90 {cx} {cy})"/>'
        )
        offset += seg

    center_text = f"{total}" if total < 10000 else f"{total / 1000:.1f}k"
    parts.append(f'<text class="c" x="{cx}" y="{cy - 2}" text-anchor="middle">{center_text}</text>')
    parts.append(
        f'<text class="cs" x="{cx}" y="{cy + 14}" text-anchor="middle">{esc(unit)}</text>'
    )

    legend_x = 210
    col_w = (width - legend_x - 16) / cols
    for index, (name, count) in enumerate(items):
        col = index // per_col
        row = index % per_col
        x = legend_x + col * col_w
        y = legend_top + row * row_h
        color = color_for(name, index)
        percent = count / total * 100
        parts.append(f'<rect x="{x:.1f}" y="{y - 9:.1f}" width="9" height="9" rx="2" fill="{color}"/>')
        parts.append(
            f'<text class="l" x="{x + 14:.1f}" y="{y:.1f}">{esc(name)} '
            f'<tspan fill="#9aa5ce">{percent:.0f}%</tspan></text>'
        )

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def write(path, svg):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(svg)


def main():
    if not TOKEN:
        sys.exit("GITHUB_TOKEN is required")
    login()
    repos = owned_repos()

    repo_counts = {}
    commit_counts = {}
    for repo in repos:
        lang = repo.get("language")
        if not lang:
            continue
        repo_counts[lang] = repo_counts.get(lang, 0) + 1
        commits = authored_commits(repo["full_name"])
        if commits:
            commit_counts[lang] = commit_counts.get(lang, 0) + commits

    write(OUT_REPO, render(repo_counts, "Top Languages by Repo", "repos"))
    write(OUT_COMMIT, render(commit_counts, "Top Languages by Commit", "commits"))
    print(
        f"Wrote {OUT_REPO} ({len(repo_counts)} languages) and "
        f"{OUT_COMMIT} ({len(commit_counts)} languages)"
    )


if __name__ == "__main__":
    main()
