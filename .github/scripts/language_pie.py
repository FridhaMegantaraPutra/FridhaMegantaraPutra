#!/usr/bin/env python3
"""Generate a donut/pie chart (SVG) of languages by repository count.

Read-only against GitHub. Counts primary language across the user's owned,
non-fork repositories (private included). Unlike the official card, this does
not cut to the top 5, so smaller languages such as Rust still get a slice.
"""

import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.environ.get("LANG_PIE_OUT") or os.path.join(ROOT, "assets", "languages-pie.svg")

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


def render(counts):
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
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Top languages by repo">',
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
        f'<text class="t" x="24" y="34">Top Languages by Repo</text>',
        f'<text class="s" x="24" y="52">{total} repos · by primary language</text>',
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

    parts.append(f'<text class="c" x="{cx}" y="{cy - 2}" text-anchor="middle">{total}</text>')
    parts.append(
        f'<text class="cs" x="{cx}" y="{cy + 14}" text-anchor="middle">repos</text>'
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


def main():
    if not TOKEN:
        sys.exit("GITHUB_TOKEN is required")
    counts = {}
    for repo in owned_repos():
        lang = repo.get("language")
        if lang:
            counts[lang] = counts.get(lang, 0) + 1
    svg = render(counts)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as handle:
        handle.write(svg)
    print(f"Wrote {OUT} ({len(counts)} languages)")


if __name__ == "__main__":
    main()
