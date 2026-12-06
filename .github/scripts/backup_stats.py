#!/usr/bin/env python3
"""Non-destructive backup of GitHub commit/contribution statistics.

Read-only against GitHub (GET + GraphQL queries only). Writes JSON snapshots
into the local `stats/` folder so the history survives even if repository or
organization access is lost later. Nothing on GitHub is modified or deleted.
"""

import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.github.com"
GRAPHQL = "https://api.github.com/graphql"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT_DIR = os.environ.get("STATS_OUT_DIR") or os.path.join(ROOT, "stats")

TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
USERNAME = os.environ.get("GITHUB_USERNAME") or ""

OWNER_TOTAL = "total_contributions"


def _request(url, *, method="GET", payload=None):
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "commit-stats-backup",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body) if body else None


def graphql(query, variables):
    result = _request(GRAPHQL, method="POST", payload={"query": query, "variables": variables})
    if result.get("errors"):
        raise RuntimeError(f"GraphQL error: {result['errors']}")
    return result["data"]


def get_repo_meta(full_name):
    try:
        repo = _request(f"{API}/repos/{full_name}")
    except urllib.error.HTTPError:
        return None
    return {
        "full_name": repo.get("full_name"),
        "url": repo.get("html_url"),
        "private": repo.get("private"),
        "fork": repo.get("fork"),
        "archived": repo.get("archived"),
        "description": repo.get("description"),
        "primary_language": repo.get("language"),
        "stars": repo.get("stargazers_count"),
        "forks": repo.get("forks_count"),
        "open_issues": repo.get("open_issues_count"),
        "size_kb": repo.get("size"),
        "default_branch": repo.get("default_branch"),
        "created_at": repo.get("created_at"),
        "pushed_at": repo.get("pushed_at"),
    }


def get_latest_authored_commit(full_name):
    try:
        commits = _request(
            f"{API}/repos/{full_name}/commits"
            f"?author={urllib.parse.quote(USERNAME)}&per_page=1"
        )
    except urllib.error.HTTPError:
        return None
    if not commits:
        return None
    commit = commits[0]
    info = commit.get("commit", {})
    return {
        "sha": commit.get("sha"),
        "date": info.get("author", {}).get("date"),
        "message": (info.get("message") or "").splitlines()[0][:200],
        "url": commit.get("html_url"),
    }


def collect():
    viewer = graphql(
        """
        query {
          viewer {
            login
            createdAt
            organizations(first: 100) { nodes { login } }
          }
        }
        """,
        {},
    )["viewer"]

    login = viewer["login"]
    global USERNAME
    if not USERNAME:
        USERNAME = login
    orgs = {node["login"].lower() for node in viewer["organizations"]["nodes"]}
    created = dt.datetime.fromisoformat(viewer["createdAt"].replace("Z", "+00:00"))
    current_year = dt.datetime.now(dt.timezone.utc).year

    contributions = {}
    yearly = []
    for year in range(created.year, current_year + 1):
        data = graphql(
            """
            query($from: DateTime!, $to: DateTime!) {
              viewer {
                contributionsCollection(from: $from, to: $to) {
                  totalCommitContributions
                  totalPullRequestContributions
                  totalIssueContributions
                  totalPullRequestReviewContributions
                  commitContributionsByRepository(maxRepositories: 100) {
                    repository { nameWithOwner }
                    contributions { totalCount }
                  }
                }
              }
            }
            """,
            {
                "from": f"{year}-01-01T00:00:00Z",
                "to": f"{year}-12-31T23:59:59Z",
            },
        )["viewer"]["contributionsCollection"]

        yearly.append(
            {
                "year": year,
                "commits": data["totalCommitContributions"],
                "pull_requests": data["totalPullRequestContributions"],
                "issues": data["totalIssueContributions"],
                "reviews": data["totalPullRequestReviewContributions"],
            }
        )

        for entry in data["commitContributionsByRepository"]:
            full_name = entry["repository"]["nameWithOwner"]
            bucket = contributions.setdefault(
                full_name, {"full_name": full_name, "by_year": {}, OWNER_TOTAL: 0}
            )
            count = entry["contributions"]["totalCount"]
            bucket["by_year"][str(year)] = count
            bucket[OWNER_TOTAL] += count

    repos = {}
    for full_name in sorted(contributions):
        entry = contributions[full_name]
        meta = get_repo_meta(full_name)
        latest = get_latest_authored_commit(full_name)
        repos[full_name] = {
            "full_name": full_name,
            OWNER_TOTAL: entry[OWNER_TOTAL],
            "contributions_by_year": entry["by_year"],
            "latest_authored_commit": latest,
            "repo": meta,
        }

    grouped = {}
    for full_name, data in repos.items():
        owner = full_name.split("/", 1)[0]
        if owner.lower() == login.lower():
            category = "personal"
        elif owner.lower() in orgs:
            category = "organizations"
        else:
            category = "external"
        grouped.setdefault(category, {}).setdefault(owner.lower(), {})[full_name] = data

    return {
        "username": login,
        "organizations": sorted(orgs),
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "yearly_contributions": yearly,
        "repositories": repos,
        "grouped": grouped,
    }


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")


def main():
    if not TOKEN:
        sys.exit("GITHUB_TOKEN is required")
    data = collect()
    login = data["username"].lower()

    for category, owners in data["grouped"].items():
        for owner, repos in owners.items():
            total = sum(repo[OWNER_TOTAL] for repo in repos.values())
            payload = {
                "owner": owner,
                "category": category,
                "generated_at": data["generated_at"],
                "total_contributions": total,
                "repo_count": len(repos),
                "repositories": repos,
            }
            write_json(os.path.join(OUT_DIR, category, f"{owner}.json"), payload)

    summary = {
        "username": data["username"],
        "generated_at": data["generated_at"],
        "organizations": data["organizations"],
        "yearly_contributions": data["yearly_contributions"],
        "total_contributions": sum(r[OWNER_TOTAL] for r in data["repositories"].values()),
        "repo_count": len(data["repositories"]),
        "owners": {
            category: {
                owner: {
                    "total_contributions": sum(r[OWNER_TOTAL] for r in repos.values()),
                    "repo_count": len(repos),
                }
                for owner, repos in owners.items()
            }
            for category, owners in data["grouped"].items()
        },
    }
    write_json(os.path.join(OUT_DIR, "summary.json"), summary)

    print(
        f"Backed up {summary['repo_count']} repos / "
        f"{summary['total_contributions']} contributions for {data['username']}"
    )


if __name__ == "__main__":
    main()
