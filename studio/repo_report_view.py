"""Render a public GitHub repository's annual snapshot as standalone HTML."""

import re
from datetime import date
from html import escape
from urllib.parse import urlencode

from report_view import (
    GITHUB, LOGIN, STYLE, _clock_story, _link, _merged_by, _repo_label, _repo_url, _time, _work_mix,
)


SHA = re.compile(r"[a-fA-F0-9]{40}")
UTC_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
FEATURED_AUTHORS = 10


def _monthly_commits(months, complete):
    peak = max(months)
    if not peak:
        reading = ("统计区间内没有提交记录。" if complete else
                   "本次扫描未收录到统计区间内的提交。")
    elif len(months) == 1:
        reading = f"1 月截至统计日记录了 {peak:,} 次提交。"
    else:
        leaders = [str(month) for month, count in enumerate(months, 1) if count == peak]
        if len(leaders) == len(months):
            reading = f"图中的各月均记录了 {peak:,} 次提交。"
        elif len(leaders) == 1:
            reading = f"{leaders[0]} 月的提交数最多，共 {peak:,} 次。"
        else:
            reading = f"{'、'.join(leaders)} 月的提交数并列最多，各有 {peak:,} 次。"
    if peak and not complete:
        reading = f"按本次收录的提交统计，{reading}"

    bars = []
    for month, count in enumerate(months, 1):
        level = 100 * count / peak if peak else 0
        bars.append(f"""
<li class="month">
  <span class="month-name">{month} 月</span>
  <span class="month-count">{count:,}</span>
  <span class="month-track" aria-hidden="true"><span class="bar" style="--level:{level:.4f}%"></span></span>
</li>""")
    return f"""
<figure class="commit-months">
  <figcaption><h3>每月提交</h3><p>{reading}</p></figcaption>
  <ol class="months" role="list">{''.join(bars)}</ol>
</figure>"""


def _commit_section(data, end, repo_url, pr_complete):
    complete = data["commit_complete"]
    commits_label = "提交" if complete else "已收录提交"
    days_label = "有提交的天数" if complete else "记录到提交的天数"
    pr_label = "发起 PR" if pr_complete else "PR 搜索匹配"
    scope = "按 UTC 统计区间内的去重提交数，包含合并提交。每份报告最多扫描 10,000 条提交。"
    if not complete:
        scope += "提交历史覆盖不完整，提交数、活跃天数、月度分布和作者排名均以已收录记录为准。"

    branch = f"<bdi>{escape(data['branch'])}</bdi> 分支" if data["branch"] else "仓库"
    head = data["head"]
    if head is None:
        snapshot = f"{branch}在本次快照中没有可供扫描的提交。"
    else:
        head_url = f"{repo_url}/commit/{head}" if repo_url and SHA.fullmatch(head) else None
        head_link = _link(head_url, f"<code>{escape(head)}</code>")
        snapshot = f"从{branch}的快照提交 {head_link} 回溯其可达历史。"

    return f"""
<section aria-labelledby="overview">
  <h2 id="overview">年度概览</h2>
  <dl class="metrics">
    <div><dt>{commits_label}</dt><dd><strong>{data['commits']:,}</strong><span class="unit">次</span></dd></div>
    <div><dt>{days_label}</dt><dd><strong>{data['active_days']:,}</strong><span class="unit">天</span></dd></div>
    <div><dt>{pr_label}</dt><dd><strong>{data['pr_total']:,}</strong><span class="unit">条</span></dd></div>
  </dl>
  <p class="scope snapshot">{snapshot} {scope}</p>
  {_monthly_commits(data['months'][:end.month], complete)}
</section>"""


def _author_section(authors, unlinked, complete):
    observed = "区间内的提交" if complete else "已收录的提交"
    account_count = len(authors)
    if account_count:
        story = f"{observed}按主要作者归属到 {account_count:,} 个 GitHub 账号。"
    else:
        story = f"{observed}中没有关联到 GitHub 账号的主要作者。"
    scope = "每条提交按主要作者计一次，统计包含机器人账号。"
    if unlinked:
        story += f"另有 {unlinked:,} 次提交未关联 GitHub 账号。" if account_count else f"共有 {unlinked:,} 次此类提交。"

    ranked = sorted(authors.items(), key=lambda entry: (-entry[1], entry[0].lower(), entry[0]))
    rows = []
    previous_count = None
    for position, (login, count) in enumerate(ranked[:FEATURED_AUTHORS], 1):
        if count != previous_count:
            rank = position
            previous_count = count
        profile_url = f"{GITHUB}/{login}" if LOGIN.fullmatch(login) else None
        name = _link(profile_url, f'<bdi class="repo-name">{escape(login)}</bdi>')
        rows.append(f'<tr><th scope="row">{name}</th><td>{rank}</td><td>{count:,}</td></tr>')

    table = ""
    if rows:
        if account_count > FEATURED_AUTHORS:
            scope += f"下表展示提交数居前的 {FEATURED_AUTHORS} 个账号，同数时按账号名排列。"
        table = f"""
<table class="repo-table" aria-label="主要作者提交排名">
  <thead><tr><th scope="col">GitHub 账号</th><th scope="col">排名</th><th scope="col">提交数</th></tr></thead>
  <tbody>{''.join(rows)}</tbody>
</table>"""
    return f"""
<section class="narrative" aria-labelledby="authors">
  <h2 id="authors">社区参与</h2>
  <div class="stories">
    <p class="story">{story}</p>
    <p class="scope">{scope}</p>
    {table}
  </div>
</section>"""


def _pull_section(pulls, total, complete, cutoff):
    observed = len(pulls)
    if observed:
        merged = sum(_merged_by(pull, cutoff) for pull in pulls)
        opening = (f"统计区间内共发起 {observed:,} 条公开 PR。" if complete else
                   f"GitHub 搜索匹配 {total:,} 条公开 PR，本次收录了 {observed:,} 条明细。")
        story = f"{opening}截至 {_time(cutoff)}，其中 {merged:,} 条已合并。{_work_mix(pulls)}"
    elif complete:
        story = "统计区间内没有向该仓库发起的公开 PR。"
    else:
        story = f"GitHub 搜索匹配 {total:,} 条公开 PR，本次未取得明细。合并情况与发起时刻暂无数据。"

    scope = "统计向该仓库发起的公开 PR，覆盖所有目标分支。明细按发起时间从早到晚最多收录前 1,000 条。"
    if not complete:
        scope += "明细覆盖不完整，合并数和发起时刻仅反映已收录的 PR。"
    clock = ""
    if observed:
        # The shared formatter interpolates GitHub's fixed-width UTC timestamps into HTML.
        if all(UTC_STAMP.fullmatch(pull["created_at"]) for pull in pulls):
            clock = _clock_story(pulls)
        else:
            scope += "部分明细的发起时刻格式无法识别，无法汇总最早与最晚的发起时刻。"

    return f"""
<section class="narrative" aria-labelledby="pulls">
  <h2 id="pulls">公开 PR</h2>
  <div class="stories">
    <p class="story">{story}</p>
    {clock}
    <p class="scope">{scope}</p>
  </div>
</section>"""


def render_repo_report(data) -> str:
    """Render a collected repository snapshot without contacting GitHub."""
    repo = data["repo"]
    year = data["year"]
    as_of = date.fromisoformat(data["as_of"])
    end = min(as_of, date(year, 12, 31))
    start, until, cutoff = date(year, 1, 1).isoformat(), end.isoformat(), as_of.isoformat()
    repo_url = _repo_url(repo)
    repo_key = repo.lower()
    pulls = [pull for pull in data["pulls"]
             if pull["repo"].lower() == repo_key and start <= pull["created"] <= until]
    pr_complete = data["pr_complete"] and len(pulls) == data["pr_total"]
    query = f"repo:{repo} is:pr is:public created:{start}..{until}"
    search = f"{GITHUB}/search?" + urlencode({"q": query, "type": "pullrequests"}) if repo_url else None

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#f6f4ec">
  <title>{escape(repo)} · {year} GitHub 仓库年度报告</title>
  <style>{STYLE}
    .snapshot code {{ font-family: var(--mono); overflow-wrap: anywhere; }}
    .commit-months {{ margin-top: 1.35rem; }}
  </style>
</head>
<body>
<div class="page">
  <header class="masthead">
    <span class="brand">Replay Studio</span>
    <a class="back-link" href="../../?kind=repo-report">生成仓库年报 <span aria-hidden="true">↗</span></a>
  </header>
  <main>
    <header class="hero">
      <p class="profile">{_link(repo_url, _repo_label(repo))}</p>
      <h1><span class="year">{year}</span> <span>GitHub 仓库年度报告</span></h1>
      <p class="period">统计区间 {_time(start)} 至 {_time(until)}（含首尾，UTC）</p>
    </header>
    {_commit_section(data, end, repo_url, pr_complete)}
    {_pull_section(pulls, data['pr_total'], pr_complete, cutoff)}
    {_author_section(data['authors'], data['unlinked'], data['commit_complete'])}
  </main>
  <footer class="sources" aria-label="数据来源">
    <p>公开 PR · {_link(search, '在 GitHub 搜索统计区间内向该仓库发起的公开 PR')}</p>
  </footer>
</div>
</body>
</html>"""
