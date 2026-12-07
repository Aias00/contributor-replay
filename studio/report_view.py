"""Render a GitHub contribution report as a standalone HTML document."""

import re
from datetime import date
from html import escape
from urllib.parse import urlencode


GITHUB = "https://github.com"
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
REPO = re.compile(rf"{LOGIN.pattern}/[A-Za-z0-9_.-]{{1,100}}")
WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
FEATURED_REPOS = 5

STYLE = """
:root {
  color-scheme: light;
  --paper: #f6f4ec;
  --ink: #17261e;
  --muted: #4b5d52;
  --green: #1d593f;
  --rule: #aebcb0;
  --track: #e0e6dc;
  --serif: "Noto Serif CJK SC", "Songti SC", "SimSun", Georgia, serif;
  --sans: "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", system-ui, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, "SFMono-Regular", Consolas, monospace;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font: 1rem/1.75 var(--sans);
}
a { color: var(--green); text-underline-offset: .22em; overflow-wrap: anywhere; }
a:hover { text-decoration-thickness: 2px; }
a:focus-visible, summary:focus-visible { outline: 2px solid var(--green); outline-offset: 4px; }
bdi { overflow-wrap: anywhere; }
h1, h2, h3, p, figure, dl { margin: 0; }
h1, h2, h3 { font-family: var(--serif); line-height: 1.25; }
.page { width: min(72rem, 100% - 2 * clamp(1.1rem, 5vw, 4.5rem)); margin-inline: auto; }
.masthead {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  flex-wrap: wrap;
  gap: .35rem 1rem;
  padding-block: 1.1rem .85rem;
  border-bottom: 1px solid var(--ink);
  font-size: .875rem;
}
.brand, .profile { font-family: var(--mono); font-weight: 700; }
.hero {
  padding-block: clamp(2rem, 7vw, 5.25rem) clamp(1.65rem, 4vw, 3rem);
  border-bottom: 2px solid var(--green);
}
.profile { display: inline-block; margin-bottom: 1rem; }
.hero h1 {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: .25rem clamp(1rem, 3.5vw, 2.75rem);
  color: var(--green);
  font-size: clamp(2rem, 5.6vw, 4.55rem);
  font-weight: 800;
}
.year {
  font: 700 clamp(4.6rem, 14vw, 11rem)/.88 Georgia, serif;
  letter-spacing: -.065em;
  padding-inline-end: .065em;
  font-variant-numeric: lining-nums tabular-nums;
}
.period { margin-top: 1.3rem; color: var(--muted); font-size: .9rem; }
.period time { font: .9rem var(--mono); white-space: nowrap; }
section { padding-block: clamp(2rem, 5vw, 4rem); border-bottom: 1px solid var(--rule); }
h2 { margin-bottom: .9rem; font-size: clamp(1.5rem, 3.6vw, 2.65rem); }
h3 { margin-bottom: .3rem; font-size: 1.2rem; }
.scope, figcaption p, .repo-table small, .sources p {
  color: var(--muted);
  font-size: .875rem;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin-block: 1.35rem 1.1rem;
  padding-block: .8rem;
  border-block: 1px solid var(--rule);
}
.metrics div { padding-inline: clamp(.4rem, 2vw, 1.5rem); }
.metrics div:first-child { padding-inline-start: 0; }
.metrics div:last-child { padding-inline-end: 0; }
.metrics div + div { border-inline-start: 1px solid var(--rule); }
.metrics dt { color: var(--muted); font-size: .875rem; }
.metrics dd { margin: 0; overflow-wrap: anywhere; line-height: 1.15; }
.metrics strong { font: 700 clamp(1.55rem, 5vw, 4rem)/1.15 Georgia, serif; }
.unit { margin-inline-start: .25em; color: var(--muted); font-size: .8rem; }
.charts {
  display: grid;
  grid-template-columns: minmax(0, 2.1fr) minmax(0, 1fr);
  gap: clamp(1.5rem, 4vw, 3.25rem);
  margin-top: 2rem;
}
.months, .weekdays { padding: 0; list-style: none; }
.months {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: .6rem .32rem;
  margin: .85rem 0 0;
}
.month {
  display: grid;
  grid-template-rows: 1fr auto auto;
  align-items: end;
  min-width: 0;
  text-align: center;
}
.month-track {
  grid-row: 2;
  display: flex;
  align-items: end;
  width: 100%;
  height: 7rem;
  border-bottom: 1px solid var(--rule);
}
.bar { display: block; background: var(--green); }
.month .bar { width: 62%; margin-inline: auto; height: var(--level); }
.month-count, .month-name, .weekday-count { font-family: var(--mono); font-size: .75rem; }
.month-count { grid-row: 1; overflow-wrap: anywhere; line-height: 1.25; margin-bottom: .25rem; }
.month-name { grid-row: 3; color: var(--muted); white-space: nowrap; }
.month > * { grid-column: 1; }
.weekdays { display: grid; gap: .3rem; margin: .85rem 0 0; }
.weekday {
  display: grid;
  grid-template-columns: 2.1rem minmax(1rem, 1fr) auto;
  align-items: center;
  gap: .45rem;
  font-size: .8rem;
}
.weekday-track { display: block; height: .5rem; background: var(--track); }
.weekday .bar { width: var(--level); height: 100%; }
.weekday-count { text-align: right; }
.narrative {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2.1fr);
  gap: .45rem clamp(1.5rem, 5vw, 4.25rem);
}
.stories > * + * { margin-top: .8rem; }
.story { font: 500 clamp(1rem, 1.55vw, 1.24rem)/1.9 var(--serif); }
.repo-name { font-family: var(--mono); }
.repo-table { width: 100%; table-layout: fixed; margin-top: .85rem; border-collapse: collapse; }
.repo-table th, .repo-table td {
  padding: .65rem .2rem;
  border-bottom: 1px solid var(--rule);
  text-align: right;
  vertical-align: top;
  overflow-wrap: anywhere;
}
.repo-table thead th { color: var(--muted); font-size: .84rem; }
.repo-table tr > :first-child { padding-inline-start: 0; text-align: left; }
.repo-table tr > :last-child { padding-inline-end: 0; }
.repo-table tr > :not(:first-child) { width: clamp(3.5rem, 17vw, 8rem); }
.repo-table tbody th { font-weight: 500; }
.repo-table td { font-family: var(--mono); font-variant-numeric: tabular-nums; }
.repo-table small { display: block; }
details { margin-top: 1rem; }
summary { width: fit-content; cursor: pointer; color: var(--green); font-weight: 650; }
.sources { padding-block: 1.5rem 2.5rem; }
.sources p + p { margin-top: .45rem; }
@media (max-width: 53rem) {
  .charts { grid-template-columns: minmax(0, 1fr); }
  .narrative { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 32rem) {
  .months { grid-template-columns: repeat(6, minmax(0, 1fr)); }
  .metrics dt { font-size: .8rem; }
  .month-track { height: 5rem; }
}
@page { margin: 13mm; }
@media print {
  :root { --paper: #fff; --ink: #141414; --muted: #393939; --green: #173d2c; }
  body { font-size: 10pt; }
  .page { width: 100%; }
  .masthead { padding-top: 0; }
  .back-link { display: none; }
  .hero, section { padding-block: 1rem; }
  .hero h1 { font-size: 28pt; }
  .year { font-size: 64pt; }
  h2 { font-size: 18pt; }
  h2, figcaption, summary { break-after: avoid; }
  .metrics, figure, tr { break-inside: avoid; }
  .charts { grid-template-columns: minmax(0, 2.1fr) minmax(0, 1fr); gap: 1rem; }
  .months { grid-template-columns: repeat(12, minmax(0, 1fr)); }
  .month-track { height: 4rem; }
  .bar { border: 0 solid var(--green); print-color-adjust: exact; }
  .month .bar { border-inline-width: 1px; }
  .weekday .bar { border-top-width: 2px; }
  .story { font-size: 11pt; }
  .sources { padding-block: .8rem 0; }
}
"""


def _link(url, label):
    return f'<a href="{escape(url)}">{label}</a>' if url else label


def _time(day):
    return f'<time datetime="{day}">{day}</time>'


def _repo_url(repo):
    if REPO.fullmatch(repo) and repo.split("/")[1] not in (".", ".."):
        return f"{GITHUB}/{repo}"
    return None


def _repo_label(repo):
    return f'<bdi class="repo-name">{escape(repo)}</bdi>'


def _pr_search(login, start, cutoff, repo=None):
    if not LOGIN.fullmatch(login) or (repo is not None and not _repo_url(repo)):
        return None
    query = f"is:pr is:public author:{login} created:{start}..{cutoff}"
    if repo is not None:
        query += f" repo:{repo}"
    return f"{GITHUB}/search?" + urlencode({"q": query, "type": "pullrequests"})


def _merged_by(pull, cutoff):
    merged = pull["merged"]
    return merged is not None and pull["created"] <= merged <= cutoff


def _project_groups(pulls, start, cutoff):
    projects = {}
    for pull in pulls:
        if start <= pull["created"] <= cutoff:
            projects.setdefault(pull["repo"].lower(), []).append(pull)
    return sorted(projects.values(), key=lambda group: (-len(group), group[0]["repo"].lower()))


def _pr_evidence(pull, cutoff):
    repo = _repo_url(pull["repo"])
    number = pull["number"]
    url = f"{repo}/pull/{number}" if repo and type(number) is int and number > 0 else None
    title = escape(pull["title"].strip()) or "无标题"
    quote = _link(url, f'「<bdi>{title}</bdi>」')
    return f"{quote}（已合并）" if _merged_by(pull, cutoff) else quote


def _representative_titles(group, cutoff, count):
    # Lead with an example merged by the cutoff. For a second example, favor
    # a different title from the other end of the project's observed timeline.
    ordered = sorted(group, key=lambda pull: (pull["created"], pull["number"]))
    first = next((pull for pull in ordered if _merged_by(pull, cutoff)), ordered[0])
    titles = [_pr_evidence(first, cutoff)]
    if count > 1:
        other = next(
            (pull for pull in reversed(ordered)
             if pull["title"].strip().casefold() != first["title"].strip().casefold()),
            None,
        )
        if other is not None:
            titles.append(_pr_evidence(other, cutoff))
    return "和".join(titles)


def _work_mix(pulls):
    # Count only explicit conventional-commit labels, without guessing from repository names.
    kinds = {"feat": "功能开发", "fix": "问题修复", "docs": "文档", "refactor": "重构",
             "test": "测试", "perf": "性能优化", "ci": "持续集成"}
    counts = {}
    for pull in pulls:
        match = re.match(r"^\s*\[?(?:type:\s*)?(feat|fix|docs|refactor|test|perf|ci)(?=[:(!\]\s])",
                         pull["title"], re.IGNORECASE)
        if match:
            label = kinds[match[1].lower()]
            counts[label] = counts.get(label, 0) + 1
    if not counts:
        return ""
    leaders = sorted(counts, key=lambda label: -counts[label])[:2]
    labels = "、".join(f"{label}（{counts[label]:,} 条）" for label in leaders)
    return f"其中 {sum(counts.values()):,} 条 PR 在标题中标明了改动类型，出现最多的是{labels}。"


def _project_story(groups, observed, cutoff, complete):
    first = groups[0]
    repo = _repo_label(first[0]["repo"])
    population = "全部" if complete else "已收录的"
    if len(groups) == 1:
        focus = f"{population} {observed:,} 条公开 PR 都投向 {repo}。"
    else:
        rank = "并列最多" if len(groups[1]) == len(first) else "数量最多"
        focus = (
            f"在{population} {observed:,} 条公开 PR 涉及的 {len(groups):,} 个仓库中，"
            f"{repo} 收到 {len(first):,} 条，{rank}。"
        )
    story = [
        f'<p class="story">{focus}其中包括 {_representative_titles(first, cutoff, 2)}。</p>'
    ]
    if len(groups) > 1:
        second = groups[1]
        repo = _repo_label(second[0]["repo"])
        evidence = _representative_titles(second, cutoff, 1)
        remaining = observed - len(first) - len(second)
        spread = (
            f"其余 {remaining:,} 条分布在另外 {len(groups) - 2:,} 个仓库。"
            if remaining else ""
        )
        story.append(
            f'<p class="story">在 {repo} 发起的 {len(second):,} 条 PR 中，'
            f'有 {evidence}。{spread}</p>'
        )
    pulls = [pull for group in groups for pull in group]
    merged_count = sum(_merged_by(pull, cutoff) for pull in pulls)
    story.append(f'<p class="story">截至 {_time(cutoff)}，已收录的 PR 中有 {merged_count:,} 条合并。'
                 f'{_work_mix(pulls)}</p>')
    return "\n".join(story)


def _repo_table(groups, login, start, cutoff, label):
    rows = []
    for group in groups:
        repo = group[0]["repo"]
        name = _link(_repo_url(repo), _repo_label(repo))
        search = _pr_search(login, start, cutoff, repo)
        source = f"<small>{_link(search, '按作者与日期查 PR')}</small>" if search else ""
        merged = sum(_merged_by(pull, cutoff) for pull in group)
        rows.append(
            f'<tr><th scope="row">{name}{source}</th>'
            f"<td>{len(group):,}</td><td>{merged:,}</td></tr>"
        )
    return f"""
<table class="repo-table" aria-label="{label}">
  <thead><tr><th scope="col">仓库</th><th scope="col">发起</th><th scope="col">已合并</th></tr></thead>
  <tbody>{''.join(rows)}</tbody>
</table>"""


def _activity_sections(activity, login, start, cutoff):
    groups = _project_groups(activity["pulls"], start, cutoff)
    observed = sum(map(len, groups))
    total = activity["total"]
    excluded = activity.get("excluded", 0)
    complete = activity["complete"] and observed + excluded == total
    if complete:
        scope = f"已核对 GitHub 搜索匹配的 {total:,} 条记录，其中 {observed:,} 条由该账号发起。"
    else:
        scope = (
            f"GitHub 搜索返回 {total:,} 条匹配，报告取得 {observed:,} 条明细。"
            "明细未收齐，文中的项目分布、合并数和举例均以已收录的结果为准。"
        )
    if excluded:
        scope += f"有 {excluded:,} 条记录的发起账号不同或无法确认，已从仓库排名和统计中排除。"
    if groups:
        story = _project_story(groups, observed, cutoff, complete)
    elif complete:
        story = '<p class="story">这段时间没有搜索到该账号发起的公开 PR。</p>'
    else:
        story = '<p class="story">本次快照没有取得可引用的 PR 明细。</p>'

    projects = ""
    if groups:
        featured = _repo_table(groups[:FEATURED_REPOS], login, start, cutoff, "发起数最多的仓库")
        rest = groups[FEATURED_REPOS:]
        remainder = ""
        if rest:
            table = _repo_table(rest, login, start, cutoff, "其余仓库")
            remainder = f"<details><summary>其余 {len(rest):,} 个仓库</summary>{table}</details>"
        projects = f"""
<section aria-labelledby="projects">
  <h2 id="projects">仓库分布</h2>
  <p class="scope">发起数取统计区间内收录的公开 PR。已合并数只计其中在截止日及以前合并的条目。</p>
  {featured}{remainder}
</section>"""
    return f"""
<section class="narrative" aria-labelledby="work">
  <h2 id="work">年度工作回顾</h2>
  <div class="stories">
    {story}
    <p class="scope">{scope}</p>
  </div>
</section>
{projects}"""


def _monthly_chart(months):
    peak = max(months)
    bars = []
    for month, count in enumerate(months, 1):
        level = 100 * count / peak if peak else 0
        bars.append(f"""
<li class="month">
  <span class="month-name">{month} 月</span>
  <span class="month-count">{count:,}</span>
  <span class="month-track" aria-hidden="true"><span class="bar" style="--level:{level:.4f}%"></span></span>
</li>""")
    if not peak:
        reading = "统计区间内没有记录到日历贡献。"
    elif len(months) == 1:
        reading = f"1 月截至统计日记录了 {peak:,} 次贡献。"
    elif all(count == peak for count in months):
        reading = f"统计区间内各月均记录了 {peak:,} 次贡献。"
    else:
        leaders = [str(month) for month, count in enumerate(months, 1) if count == peak]
        label = "、".join(leaders)
        reading = (
            f"{label} 月的贡献次数最多，共 {peak:,} 次。"
            if len(leaders) == 1 else f"{label} 月并列最多，各有 {peak:,} 次。"
        )
    return f"""
<figure>
  <figcaption><h3>每月贡献</h3><p>{reading}</p></figcaption>
  <ol class="months" role="list">{''.join(bars)}</ol>
</figure>"""


def _weekday_chart(counts, days):
    averages = [count / day if day else 0 for count, day in zip(counts, days)]
    peak = max(averages)
    rows = []
    for name, count, day, average in zip(WEEKDAYS, counts, days, averages):
        level = 100 * average / peak if peak else 0
        value = f"{count:,} 次 / {day} 天" if day else "未覆盖"
        rows.append(f"""
<li class="weekday">
  <span>{name}</span>
  <span class="weekday-track" aria-hidden="true"><span class="bar" style="--level:{level:.4f}%"></span></span>
  <span class="weekday-count">{value}</span>
</li>""")
    return f"""
<figure>
  <figcaption><h3>一周中的贡献节奏</h3><p>条长表示日均贡献，数字显示贡献次数和覆盖天数。</p></figcaption>
  <ul class="weekdays" role="list">{''.join(rows)}</ul>
</figure>"""


def _calendar_section(calendar, end):
    months = [0] * end.month
    counts = [0] * 7
    days = [0] * 7
    for entry in calendar["days"]:
        day = date.fromisoformat(entry["date"])
        count = entry["count"]
        months[day.month - 1] += count
        counts[day.weekday()] += count
        days[day.weekday()] += 1

    return f"""
<section aria-labelledby="calendar">
  <h2 id="calendar">贡献日历</h2>
  <p class="scope">来自 GitHub 个人主页显示的每日贡献次数，和公开 PR 使用不同的统计口径。</p>
  <dl class="metrics">
    <div><dt>总贡献</dt><dd><strong>{calendar['total']:,}</strong><span class="unit">次</span></dd></div>
    <div><dt>活跃天数</dt><dd><strong>{calendar['active_days']:,}</strong><span class="unit">天</span></dd></div>
    <div><dt>最长连续活跃</dt><dd><strong>{calendar['longest_streak']:,}</strong><span class="unit">天</span></dd></div>
  </dl>
  <div class="charts">
    {_monthly_chart(months)}
    {_weekday_chart(counts, days)}
  </div>
</section>"""


def render_report(calendar, activity) -> str:
    """Render the provided calendar and public PR snapshot through its cutoff."""
    login = calendar["login"]
    year = calendar["year"]
    end = date.fromisoformat(calendar["as_of"])
    start = date(year, 1, 1).isoformat()
    cutoff = end.isoformat()
    profile = f"{GITHUB}/{login}" if LOGIN.fullmatch(login) else None
    profile_label = f'<bdi>@{escape(login)}</bdi>'
    calendar_url = (
        f"{profile}?" + urlencode({"tab": "overview", "from": start, "to": cutoff})
        if profile else None
    )
    search = _pr_search(login, start, cutoff)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#f6f4ec">
  <title>{escape(login)} · {year} GitHub 年度报告</title>
  <style>{STYLE}</style>
</head>
<body>
<div class="page">
  <header class="masthead">
    <span class="brand">Replay Studio</span>
    <a class="back-link" href="../../?kind=report">生成年报 <span aria-hidden="true">↗</span></a>
  </header>
  <main>
    <header class="hero">
      <p class="profile">{_link(profile, profile_label)}</p>
      <h1><span class="year">{year}</span> <span>GitHub 年度报告</span></h1>
      <p class="period">统计区间 {_time(start)} 至 {_time(cutoff)}（含截止日，UTC）</p>
    </header>
    {_activity_sections(activity, login, start, cutoff)}
    {_calendar_section(calendar, end)}
  </main>
  <footer class="sources" aria-label="数据来源">
    <p>贡献日历 · {_link(calendar_url, 'GitHub 个人主页贡献记录')}</p>
    <p>公开 PR · {_link(search, '在 GitHub 搜索该账号在统计区间内发起的公开 PR')}</p>
  </footer>
</div>
</body>
</html>"""
