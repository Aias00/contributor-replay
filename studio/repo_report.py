"""Collect a default-branch commit snapshot and a repository-wide annual PR cohort."""
import json
from collections import Counter
from datetime import datetime, timezone

from annual_report import collect_pulls
from generate import GitHub, MAX_COMMITS, PAGE_SIZE, decode_json, public_repository, valid_sha
from repo_report_view import render_repo_report


def commit_stats(api, path, head, start, end, progress):
    months = [0] * 12
    days = set()
    authors = Counter()
    seen = set()
    unlinked = 0
    complete = True
    if head:
        params = {"sha": head, "since": start, "until": end}
        limit = MAX_COMMITS // PAGE_SIZE
        pages = api.pages(path + "/commits", progress, "正在整理年度提交", limit + 1, params=params)
        for page, rows in enumerate(pages, 1):
            if page > limit:
                complete = not rows
                break
            for row in rows:
                sha = row["sha"]
                if not valid_sha(sha):
                    raise ValueError("GitHub 返回了无效的提交 SHA")
                stamp = row["commit"]["committer"]["date"]
                if sha in seen or not start <= stamp <= end:
                    continue
                seen.add(sha)
                days.add(stamp[:10])
                months[int(stamp[5:7]) - 1] += 1
                login = (row.get("author") or {}).get("login")
                if login:
                    authors[login.casefold()] += 1
                else:
                    unlinked += 1
    return {"months": months, "commits": len(seen), "commit_complete": complete, "authors": dict(authors),
            "active_days": len(days), "unlinked": unlinked}


def collect_repository(core, repo, year, cutoff, progress):
    metadata = public_repository(core, repo)
    canonical = metadata["full_name"]
    branch = metadata["default_branch"]
    path = "/repos/" + canonical
    body, _ = core.request(path + "/commits", params={"sha": branch, "per_page": 1}, missing={409: None})
    tip = decode_json(body, list) if body is not None else []
    head = tip[0]["sha"] if tip else None
    if head is not None and not valid_sha(head):
        raise ValueError("无法固定默认分支的提交快照")
    stats = commit_stats(core, path, head, f"{year}-01-01T00:00:00Z", cutoff + "T23:59:59Z", progress)
    return {"repo": canonical, "year": year, "as_of": cutoff, "branch": branch, "head": head, **stats}


def generate_repo_report(job, output, staging, state, progress):
    repo, year = job["repo"], job["year"]
    generated = datetime.fromtimestamp(job["created"], timezone.utc)
    end = min(generated, datetime(year, 12, 31, 23, 59, 59, tzinfo=timezone.utc))
    cutoff = end.date().isoformat()
    cache = staging / "api-cache"
    cache.mkdir(exist_ok=True)
    saved = staging / "commit-stats.json"
    if saved.exists():
        data = json.loads(saved.read_text(encoding="utf-8"))
    else:
        core = GitHub(cache, state / "github-next-request", anonymous=True)
        data = collect_repository(core, repo, year, cutoff, progress)
        temporary = staging / "commit-stats.tmp"
        temporary.write_text(json.dumps(data), encoding="utf-8")
        temporary.replace(saved)
    search = GitHub(cache, state / "github-search-next-request", anonymous=True)
    activity = collect_pulls(search, year, cutoff, progress, repo=data["repo"])
    data.update(pr_total=activity["total"], pr_complete=activity["complete"] and not activity["excluded"],
                pulls=activity["pulls"])
    output.mkdir()
    (output / "index.html").write_text(render_repo_report(data), encoding="utf-8")
    return {"kind": "repo-report", "repo": data["repo"], "ref": str(year), "year": year, "head": data["head"],
            "branch": data["branch"], "as_of": cutoff, "commits": data["commits"], "people": len(data["authors"]),
            "commit_complete": data["commit_complete"], "pr_total": data["pr_total"],
            "pr_included": len(activity["pulls"]), "pr_complete": data["pr_complete"]}
