#!/usr/bin/env python3
"""Generate a bar chart (SVG) of code languages as percentages.

Read-only against GitHub. Aggregates language bytes across the user's owned,
non-fork repositories (private included) and renders every language as a
horizontal bar with its percentage of total code.
"""

import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.environ.get("LANG_BARS_OUT") or os.path.join(ROOT, "assets", "languages-bars.svg")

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
    "Java": "#b07219",
    "Ruby": "#701516",
    "Kotlin": "#A97BFF",
    "Swift": "#F05138",
    "Dart": "#00B4AB",
    "Vue": "#41b883",
    "SCSS": "#c6538c",
    "Sass": "#a53b70",
    "Makefile": "#427819",
    "C#": "#178600",
    "PowerShell": "#012456",
    "MATLAB": "#e16737",
    "Lua": "#000080",
    "Perl": "#0298c3",
    "R": "#198CE7",
    "Scala": "#c22d40",
    "Haskell": "#5e5086",
    "Elixir": "#6e4a7e",
    "Clojure": "#db5855",
    "Zig": "#ec915c",
    "Assembly": "#6E4C13",
    "Objective-C": "#438eff",
    "Vim Script": "#199f4b",
    "Nix": "#7e7eff",
    "SQL": "#e38c00",
    "Batchfile": "#C1F12E",
    "Groovy": "#4298b8",
    "Julia": "#a270ba",
    "TeX": "#3D6117",
    "HCL": "#844FBA",
    "PLpgSQL": "#336790",
    "Astro": "#ff5a03",
    "Svelte": "#ff3e00",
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


def request(url, method="GET", payload=None):
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "language-bars",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body) if body else None


def login():
    if USERNAME:
        return USERNAME
    return request(f"{API}/user")["login"]


def owned_repos(user):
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


def aggregate(repos):
    totals = {}
    for repo in repos:
        if not repo.get("size"):
            continue
        try:
            langs = request(f"{API}/repos/{repo['full_name']}/languages")
        except urllib.error.HTTPError as err:
            print(f"warn: languages {repo['full_name']}: {err}")
            continue
        if not isinstance(langs, dict):
            continue
        for name, size in langs.items():
            totals[name] = totals.get(name, 0) + int(size)
    return totals


def color_for(name, index):
    if name in LANG_COLORS:
        return LANG_COLORS[name]
    return FALLBACK[index % len(FALLBACK)]


def esc(text):
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render(totals, repo_count):
    if not totals:
        totals = {"No languages": 1}
    total = sum(totals.values()) or 1
    items = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)

    width = 880
    pad = 24
    label_w = 150
    pct_w = 62
    row_h = 32
    top = 74
    track_x = pad + label_w
    track_w = width - track_x - pct_w - pad
    height = top + len(items) * row_h + 16

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Languages by percentage of code">',
        "<style>"
        ".t{fill:#c0caf5;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "font-size:20px;font-weight:700}"
        ".s{fill:#7aa2f7;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "font-size:12px}"
        ".l{fill:#c0caf5;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "font-size:13px}"
        ".p{fill:#9aa5ce;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "font-size:12px;font-weight:600}"
        "</style>",
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="14" fill="#1a1b26"/>',
        f'<text class="t" x="{pad}" y="36">Languages by Code</text>',
        f'<text class="s" x="{pad}" y="56">'
        f'{len(items)} languages · {repo_count} repos · percentage of bytes</text>',
    ]

    for index, (name, size) in enumerate(items):
        percent = size / total * 100
        bar_w = percent / 100 * track_w
        if size > 0:
            bar_w = max(bar_w, 3)
        color = color_for(name, index)
        center = top + index * row_h + row_h / 2
        bar_y = center - 7
        if percent >= 10:
            pct_text = f"{percent:.1f}%"
        elif percent >= 0.1:
            pct_text = f"{percent:.1f}%"
        elif percent > 0:
            pct_text = "<0.1%"
        else:
            pct_text = "0%"

        parts.append(
            f'<text class="l" x="{pad}" y="{center + 4.5:.1f}">{esc(name)}</text>'
        )
        parts.append(
            f'<rect x="{track_x}" y="{bar_y:.1f}" width="{track_w}" height="14" '
            f'rx="7" fill="#24283b"/>'
        )
        parts.append(
            f'<rect x="{track_x}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="14" '
            f'rx="7" fill="{color}"/>'
        )
        parts.append(
            f'<text class="p" x="{track_x + track_w + 10}" y="{center + 4.5:.1f}">'
            f"{esc(pct_text)}</text>"
        )

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main():
    if not TOKEN:
        sys.exit("GITHUB_TOKEN is required")
    user = login()
    repos = owned_repos(user)
    totals = aggregate(repos)
    svg = render(totals, len(repos))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as handle:
        handle.write(svg)
    print(f"Wrote {OUT} ({len(totals)} languages from {len(repos)} repos)")


if __name__ == "__main__":
    main()
