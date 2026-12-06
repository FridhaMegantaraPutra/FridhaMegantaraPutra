#!/usr/bin/env python3
"""Non-destructive backup of GitHub commit/contribution statistics.

Read-only against GitHub (GET + GraphQL queries only). Writes JSON snapshots
into STATS_OUT_DIR (default: ./stats) so the history survives even if private
repository or organization access is lost later. Nothing on GitHub is modified.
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


def graphql(query, variables=None):
    result = _request(GRAPHQL, method="POST", payload={"query": query, "variables": variables or {}})
    if result.get("errors"):
        raise RuntimeError(f"GraphQL error: {result['errors']}")
    return result["data"]


def list_repos(affiliation):
    repos = []
    page = 1
    while True:
        batch = _request(
            f"{API}/user/repos?affiliation={affiliation}"
            f"&per_page=100&page={page}&sort=pushed&direction=desc"
        )
        if not isinstance(batch, list) or not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def authored_commits(full_name):
    """Count commits authored by USERNAME, bucketed per year (REST, read-only)."""
    total = 0
    by_year = {}
    latest = None
    page = 1
    while True:
        try:
            batch = _request(
                f"{API}/repos/{full_name}/commits"
                f"?author={urllib.parse.quote(USERNAME)}&per_page=100&page={page}"
            )
        except urllib.error.HTTPError as err:
            if err.code in (404, 409, 451):
                break
            raise
        if not isinstance(batch, list) or not batch:
            break
        for commit in batch:
            info = commit.get("commit", {})
            date = (info.get("author") or {}).get("date") or (info.get("committer") or {}).get("date")
            year = date[:4] if date else "unknown"
            by_year[year] = by_year.get(year, 0) + 1
            total += 1
            if latest is None:
                latest = {
                    "sha": commit.get("sha"),
                    "date": date,
                    "message": (info.get("message") or "").splitlines()[0][:200],
                    "url": commit.get("html_url"),
                }
        if len(batch) < 100:
            break
        page += 1
    return total, by_year, latest


def repo_meta(repo):
    owner = repo.get("owner") or {}
    return {
        "full_name": repo.get("full_name"),
        "url": repo.get("html_url"),
        "owner": {"login": owner.get("login"), "type": owner.get("type")},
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


def contribution_yearly(created_at):
    """Best-effort PR/issue/review totals per year from the contribution graph."""
    created = dt.datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    current_year = dt.datetime.now(dt.timezone.utc).year
    rows = []
    for year in range(created.year, current_year + 1):
        try:
            data = graphql(
                """
                query($from: DateTime!, $to: DateTime!) {
                  viewer {
                    contributionsCollection(from: $from, to: $to) {
                      totalPullRequestContributions
                      totalIssueContributions
                      totalPullRequestReviewContributions
                    }
                  }
                }
                """,
                {"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"},
            )["viewer"]["contributionsCollection"]
            rows.append(
                {
                    "year": year,
                    "pull_requests": data["totalPullRequestContributions"],
                    "issues": data["totalIssueContributions"],
                    "reviews": data["totalPullRequestReviewContributions"],
                }
            )
        except Exception as err:  # noqa: BLE001 - best effort only
            print(f"warn: yearly contribution query {year}: {err}")
    return rows


def discover_via_contributions(created_at):
    """Repo names the user contributed to (catches external repos too)."""
    created = dt.datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    current_year = dt.datetime.now(dt.timezone.utc).year
    found = set()
    for year in range(created.year, current_year + 1):
        try:
            data = graphql(
                """
                query($from: DateTime!, $to: DateTime!) {
                  viewer {
                    contributionsCollection(from: $from, to: $to) {
                      commitContributionsByRepository(maxRepositories: 100) {
                        repository { nameWithOwner }
                      }
                    }
                  }
                }
                """,
                {"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"},
            )["viewer"]["contributionsCollection"]
            for entry in data["commitContributionsByRepository"]:
                found.add(entry["repository"]["nameWithOwner"])
        except Exception as err:  # noqa: BLE001 - best effort only
            print(f"warn: discovery query {year}: {err}")
    return found


def collect():
    global USERNAME
    viewer = graphql(
        "query { viewer { login createdAt } }",
    )["viewer"]
    login = viewer["login"]
    if not USERNAME:
        USERNAME = login

    repo_map = {}
    for affiliation in ("owner", "organization_member"):
        try:
            for repo in list_repos(affiliation):
                repo_map[repo["full_name"]] = repo
        except urllib.error.HTTPError as err:
            print(f"warn: list repos ({affiliation}): {err}")

    for full_name in discover_via_contributions(viewer["createdAt"]):
        if full_name not in repo_map:
            try:
                repo_map[full_name] = _request(f"{API}/repos/{full_name}")
            except urllib.error.HTTPError as err:
                print(f"warn: metadata {full_name}: {err}")

    repos = {}
    for full_name, meta in sorted(repo_map.items()):
        try:
            total, by_year, latest = authored_commits(full_name)
        except Exception as err:  # noqa: BLE001 - keep going on a single repo
            print(f"warn: commits {full_name}: {err}")
            total, by_year, latest = 0, {}, None
        repos[full_name] = {
            "full_name": full_name,
            OWNER_TOTAL: total,
            "contributions_by_year": by_year,
            "latest_authored_commit": latest,
            "repo": repo_meta(meta or {}),
        }

    grouped = {}
    for full_name, data in repos.items():
        owner = full_name.split("/", 1)[0]
        owner_type = ((data.get("repo") or {}).get("owner") or {}).get("type")
        if owner.lower() == login.lower():
            category = "personal"
        elif owner_type == "Organization":
            category = "organizations"
        else:
            category = "external"
        grouped.setdefault(category, {}).setdefault(owner.lower(), {})[full_name] = data

    commits_by_year = {}
    for data in repos.values():
        for year, count in data["contributions_by_year"].items():
            commits_by_year[year] = commits_by_year.get(year, 0) + count

    yearly = {row["year"]: row for row in contribution_yearly(viewer["createdAt"])}
    for year, count in commits_by_year.items():
        if year.isdigit():
            yearly.setdefault(
                int(year),
                {"year": int(year), "pull_requests": 0, "issues": 0, "reviews": 0},
            )
            yearly[int(year)]["commits"] = count

    return {
        "username": login,
        "organizations": sorted(grouped.get("organizations", {}).keys()),
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "yearly_contributions": [yearly[y] for y in sorted(yearly)],
        "repositories": repos,
        "grouped": grouped,
    }


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")


def load_existing_owners():
    """Read previously-backed-up owner files so history is never dropped."""
    existing = {}
    for category in ("personal", "organizations", "external"):
        directory = os.path.join(OUT_DIR, category)
        if not os.path.isdir(directory):
            continue
        for name in os.listdir(directory):
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(directory, name), encoding="utf-8") as handle:
                    payload = json.load(handle)
            except (OSError, json.JSONDecodeError):
                continue
            owner = (payload.get("owner") or name[:-5]).lower()
            existing.setdefault(category, {})[owner] = payload
    return existing


def merge_with_history(current, existing):
    """Union current data with history; keep owners/repos no longer accessible."""
    merged = {}
    for category, owners in current.items():
        merged[category] = {}
        for owner, repos in owners.items():
            merged[category][owner] = {"repositories": dict(repos), "archived": False}
    for category, owners in existing.items():
        for owner, payload in owners.items():
            bucket = merged.setdefault(category, {}).setdefault(
                owner, {"repositories": {}, "archived": True}
            )
            for full_name, repo in (payload.get("repositories") or {}).items():
                bucket["repositories"].setdefault(full_name, repo)
    return merged


def main():
    if not TOKEN:
        sys.exit("GITHUB_TOKEN is required")
    data = collect()
    merged = merge_with_history(data["grouped"], load_existing_owners())

    for category, owners in merged.items():
        for owner, bucket in owners.items():
            repos = bucket["repositories"]
            total = sum(repo[OWNER_TOTAL] for repo in repos.values())
            payload = {
                "owner": owner,
                "category": category,
                "archived": bucket["archived"],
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
        "total_contributions": sum(
            repo[OWNER_TOTAL]
            for owners in merged.values()
            for bucket in owners.values()
            for repo in bucket["repositories"].values()
        ),
        "repo_count": sum(
            len(bucket["repositories"])
            for owners in merged.values()
            for bucket in owners.values()
        ),
        "owners": {
            category: {
                owner: {
                    "total_contributions": sum(
                        r[OWNER_TOTAL] for r in bucket["repositories"].values()
                    ),
                    "repo_count": len(bucket["repositories"]),
                    "active": not bucket["archived"],
                }
                for owner, bucket in owners.items()
            }
            for category, owners in merged.items()
        },
    }
    write_json(os.path.join(OUT_DIR, "summary.json"), summary)

    print(
        f"Backed up {summary['repo_count']} repos / "
        f"{summary['total_contributions']} commits for {data['username']} "
        f"(orgs: {', '.join(data['organizations']) or 'none'})"
    )


if __name__ == "__main__":
    main()
