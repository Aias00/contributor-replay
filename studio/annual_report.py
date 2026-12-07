"""Build an annual report from a public contributions calendar and authored PRs."""
import json
import re
from datetime import date, datetime

from annual_calendar import calendar_snapshot
from generate import GitHub, OWNER, PAGE_SIZE
from report_view import render_report

# GitHub search exposes at most the first 1,000 matches of a query.
MAX_PAGES = 1000 // PAGE_SIZE
PULL_URL = re.compile(rf"https://github\.com/({OWNER}/[A-Za-z0-9_.-]{{1,100}})/pull/([1-9][0-9]*)")


def pull_record(item, since, until):
    match = PULL_URL.fullmatch(item.get("html_url", ""))
    if not match:
        raise ValueError("GitHub 返回了与查询不符的 PR")
    stamp = datetime.strptime(item["created_at"], "%Y-%m-%dT%H:%M:%SZ")
    created = stamp.date().isoformat()
    if not since <= created <= until:
        raise ValueError("GitHub 返回的 PR 超出了报告时间范围")
    merged_at = item["pull_request"]["merged_at"]
    return {"repo": match[1], "number": int(match[2]), "title": item["title"],
            "created_at": item["created_at"], "created": created,
            "merged": date.fromisoformat(merged_at[:10]).isoformat() if merged_at else None}


def public_activity(api, calendar, progress):
    return collect_pulls(api, calendar["year"], calendar["as_of"], progress, login=calendar["login"])


def collect_pulls(api, year, until, progress, *, login=None, repo=None):
    since = f"{year}-01-01"
    selector = f"repo:{repo}" if repo else f"author:{login}"
    params = {"q": f"is:public is:pr {selector} created:{since}..{until}",
              "sort": "created", "order": "asc", "per_page": PAGE_SIZE}
    pulls = {}
    excluded = set()
    complete = True
    total = None
    for page in range(1, MAX_PAGES + 1):
        progress(f"正在整理公开仓库与 PR（第 {page} 页）")
        data = api.object("/search/issues", params={**params, "page": page})
        if total is None:
            total = data["total_count"]
        if data["incomplete_results"] or total != data["total_count"]:
            complete = False
        for row in data["items"]:
            # Search can include agent-created PRs associated with the human account.
            if login is not None and (row.get("user") or {}).get("login", "").lower() != login:
                excluded.add(row["id"])
                continue
            record = pull_record(row, since, until)
            if repo and record["repo"].casefold() != repo.casefold():
                excluded.add(row["id"])
                continue
            pulls[(record["repo"].lower(), record["number"])] = record
        if page * PAGE_SIZE >= total or len(data["items"]) < PAGE_SIZE:
            break
    return {"total": total, "excluded": len(excluded), "complete": complete and len(pulls) + len(excluded) == total,
            "pulls": list(pulls.values())}


def generate_report(login, year, output, progress, *, staging, cooldown_file):
    # A rate-limit wait can span UTC midnight. Keep calendar, cutoff and search pages together.
    saved = staging / "calendar.json"
    if saved.exists():
        calendar = json.loads(saved.read_text(encoding="utf-8"))
    else:
        calendar = calendar_snapshot(login, year, progress)
        temporary = staging / "calendar.tmp"
        temporary.write_text(json.dumps(calendar), encoding="utf-8")
        temporary.replace(saved)

    cache = staging / "api-cache"
    cache.mkdir(exist_ok=True)
    api = GitHub(cache, cooldown_file, anonymous=True)
    activity = public_activity(api, calendar, progress)
    output.mkdir()
    (output / "index.html").write_text(render_report(calendar, activity), encoding="utf-8")
    return {"kind": "report", **{k: v for k, v in calendar.items() if k != "days"},
            "pr_matches": activity["total"], "pr_included": len(activity["pulls"]),
            "pr_excluded": activity["excluded"], "pr_complete": activity["complete"]}
