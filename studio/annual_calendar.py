"""Save a snapshot of a signed-out GitHub profile's daily contribution counts."""
import json
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from generate import LOGIN, NoRedirects, RateLimited, USER_AGENT, rate_limit_delay

PLAYER = Path(__file__).with_name("annual")
MAX_HTML = 2 * 1024 * 1024
COUNT = re.compile(r"(No|[0-9]+(?:,[0-9]{3})*) contributions? on\s", re.I)


def normalize_profile(value, year):
    if not isinstance(value, str):
        raise ValueError("请输入 GitHub 用户名")
    login = value.strip().removeprefix("https://github.com/").rstrip("/")
    if not LOGIN.fullmatch(login) or login.endswith("-") or "--" in login:
        raise ValueError("请输入有效的 GitHub 用户名或个人主页网址")
    return login.lower(), normalize_year(year)


def normalize_year(year):
    current = datetime.now(timezone.utc).year
    if type(year) is not int or not 2008 <= year <= current:
        raise ValueError(f"请选择 2008 至 {current} 年之间的年份")
    return year


class CalendarParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.dates = {}
        self.counts = {}
        self.tip = None
        self.text = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "td" and "ContributionCalendar-day" in values.get("class", "").split():
            if values.get("id") and values.get("data-date"):
                self.dates[values["id"]] = values["data-date"]
        elif tag == "tool-tip":
            self.tip = values.get("for")
            self.text = []

    def handle_data(self, data):
        if self.tip:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "tool-tip" and self.tip:
            match = COUNT.match(" ".join("".join(self.text).split()))
            if match:
                value = match[1].lower()
                self.counts[self.tip] = 0 if value == "no" else int(value.replace(",", ""))
            self.tip = None


def calendar_days(login, start, end):
    url = f"https://github.com/users/{login}/contributions?from={start}&to={end}"
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html",
                                    "Accept-Language": "en-US"})
    try:
        with build_opener(NoRedirects()).open(request, timeout=20) as response:
            body = response.read(MAX_HTML + 1)
    except HTTPError as exc:
        if exc.code == 429 or (exc.code == 403 and exc.headers.get("Retry-After")):
            raise RateLimited(rate_limit_delay(exc.headers)) from None
        if exc.code == 404:
            raise ValueError("找不到该用户的公开贡献日历，请核对用户名") from None
        raise ValueError("GitHub 暂时无法提供该用户的公开贡献日历") from None
    except (OSError, URLError, HTTPException):
        raise ValueError("连接 GitHub 公开日历失败，请稍后重试") from None
    if len(body) > MAX_HTML:
        raise ValueError("GitHub 公开日历响应过大")
    parser = CalendarParser()
    parser.feed(body.decode("utf-8"))
    parser.close()
    counts = {day: parser.counts[key] for key, day in parser.dates.items() if key in parser.counts}
    days = []
    for offset in range((end - start).days + 1):
        day = (start + timedelta(days=offset)).isoformat()
        if day not in counts:
            raise ValueError("GitHub 未提供该年度完整的每日贡献次数，无法保存年图")
        days.append({"date": day, "count": counts[day]})
    return days


def calendar_snapshot(login, year, progress):
    login, year = normalize_profile(login, year)
    progress("正在读取 GitHub 个人主页的公开贡献日历")
    end = min(date(year, 12, 31), datetime.now(timezone.utc).date())
    days = calendar_days(login, date(year, 1, 1), end)
    active_days = total = streak = longest = 0
    for day in days:
        count = day["count"]
        total += count
        if count:
            active_days += 1
            streak += 1
            longest = max(streak, longest)
        else:
            streak = 0
    summary = {"login": login, "year": year, "total": total, "active_days": active_days,
               "longest_streak": longest, "as_of": end.isoformat()}
    return {**summary, "days": days}


def generate_annual(login, year, output, progress):
    calendar = calendar_snapshot(login, year, progress)
    shutil.copytree(PLAYER, output)
    (output / "calendar.json").write_text(json.dumps(calendar), encoding="utf-8")
    return {"kind": "annual", **{k: v for k, v in calendar.items() if k != "days"}}
