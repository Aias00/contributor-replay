"""Build one self-contained replay snapshot of a public GitHub repository."""

import base64
import hashlib
import http.client
import json
import math
import os
import re
import shutil
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import Message
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
EXAMPLE = ROOT / "examples" / "hertzbeat"
VIEWS = {
    "avatar": (DIST, "index.html", ("replay.js", "music.js", "style.css")),
    "ecg": (EXAMPLE, "ecg/index.html", ("ecg/ecg.js", "ecg/score.js", "ecg/ecg.css")),
    "constellation": (
        EXAMPLE, "constellation/index.html",
        ("constellation/stars.js", "constellation/stars.css"),
    ),
}

API = "https://api.github.com"
AVATAR_HOST = "https://avatars.githubusercontent.com"
PAGE_SIZE = 100
MAX_COMMITS = 10_000  # Includes merge commits scanned for reachability.
MAX_PARENT_LINKS = 40_000
MAX_PEOPLE = 2_000
MAX_AUTHORS_PER_COMMIT = 128
MAX_CREDITS = 100_000
MAX_LEGACY_ACCOUNTS = 100
MAX_COLLABORATIONS = 150_000
MAX_ECG_DAYS = 50_000
MIN_ECG_TIME = int(datetime(100, 1, 1, tzinfo=timezone.utc).timestamp())
MAX_API_BYTES = 12 * 1024 * 1024
MAX_CACHE_BYTES = 512 * 1024 * 1024
MAX_AVATAR_BYTES = 64 * 1024
AVATAR_SECONDS = 45
API_TIMEOUT = 15
AVATAR_TIMEOUT = 5
USER_AGENT = "contributor-replay-studio"

OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
REPO = re.compile(rf"{OWNER}/[A-Za-z0-9_.-]{{1,100}}")
SHA = re.compile(r"[0-9a-f]{40}")
LOGIN = re.compile(OWNER)
NOREPLY = re.compile(rf"(?:(?P<id>[1-9][0-9]{{0,18}})\+)?(?P<login>{OWNER})@users\.noreply\.github\.com")
CONTACT = re.compile(r"([^<>\r\n]*)<[ \t]*([^<>\s]+)[ \t]*>")
TRAILER = re.compile(r"([\w-]+):[ \t]*(.*)")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
NEXT_PAGE = re.compile(r'<([^<>]+)>\s*;\s*rel="next"')
TRAILER_BREAK = re.compile(r"\n(?:[ \t\r]*\n)+")
LINK = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>.*?</a>', re.DOTALL)
NAV = re.compile(r"(<nav\b[^>]*>)(.*?)(</nav>)", re.DOTALL)
BOTS = {
    "actions-user", "bors", "claude", "copilot", "dependabot", "dependabot-preview",
    "dromara-robot", "github actions", "github-actions", "greenkeeper", "renovate", "web-flow",
}
IMAGE_FORMATS = {
    "image/png": (".png", b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": (".jpg", b"\xff\xd8\xff"),
    "image/gif": (".gif", b"GIF8"),
    "image/webp": (".webp", b"RIFF"),
}
DEFAULT_MARK = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">
<path fill="#583887" d="M48 3 87 25v46L48 93 9 71V25Z"/>
<path fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" d="M33 68V32m0 22h17c9 0 13-6 13-14v-5"/>
<g fill="#fff"><circle cx="33" cy="29" r="7"/><circle cx="33" cy="69" r="7"/><circle cx="63" cy="30" r="7"/></g>
</svg>"""


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


class RateLimited(ValueError):
    def __init__(self, delay, *, until=None):
        self.retry_at = math.ceil(time.time() + delay if until is None else until)
        super().__init__(f"正在等待下一次 GitHub 请求，约 {delay} 秒后自动继续")


def rate_limit_delay(headers):
    now = time.time()
    retry = headers.get("Retry-After", "")
    reset = headers.get("X-RateLimit-Reset", "")
    if retry.isdecimal() and len(retry) < 10:
        when = now + int(retry)
    elif headers.get("X-RateLimit-Remaining") == "0" and reset.isdecimal() and len(reset) < 12:
        when = int(reset)
    else:
        try:
            when = parsedate_to_datetime(retry).timestamp()
        except (ValueError, TypeError, OverflowError, OSError):
            when = now + 60
    return max(1, math.ceil(when - now))


class GitHub:
    def __init__(self, cache_dir=None, cooldown_file=None, *, anonymous=False):
        self.opener = build_opener(NoRedirects())
        self.cache_dir = cache_dir
        self.cooldown_file = cooldown_file
        self.next_request = 0
        self.token = "" if anonymous else os.environ.get("STUDIO_GITHUB_TOKEN", "").strip()
        if self.token:
            if not re.fullmatch(r"ghp_[A-Za-z0-9]{36}", self.token):
                raise ValueError("STUDIO_GITHUB_TOKEN 仅支持未授予任何权限范围的 GitHub classic token")
            # An unscoped classic token grants read access to public information.
            # Validate the scope header before reading any repository response.
            self.request("/rate_limit")

    def pace(self, until):
        self.next_request = until
        if self.cooldown_file is not None:
            self.cooldown_file.write_text(str(math.ceil(until)), encoding="ascii")

    def request(self, path, *, params=None, accept="application/vnd.github+json", missing=None):
        url = API + path
        if params:
            url += "?" + urlencode(params)
        cache_file = None
        if self.cache_dir is not None and path != "/rate_limit":
            key = hashlib.sha256((url + "\n" + accept).encode()).hexdigest()
            cache_file = self.cache_dir / (key + ".json")
            if cache_file.exists():
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                body = base64.b64decode(cached["body"], validate=True)
                if len(body) > MAX_API_BYTES:
                    raise ValueError("GitHub API cache entry exceeds the page size limit")
                cached_headers = Message()
                for link in cached["links"]:
                    cached_headers.add_header("Link", link)
                return body, cached_headers
        if self.cooldown_file is not None and self.cooldown_file.exists():
            value = self.cooldown_file.read_text(encoding="ascii")
            if value.isdecimal() and len(value) < 12:
                self.next_request = max(self.next_request, int(value))
        if time.time() < self.next_request:
            raise RateLimited(max(1, math.ceil(self.next_request - time.time())), until=self.next_request)
        headers = {
            "Accept": accept,
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        try:
            with self.opener.open(Request(url, headers=headers), timeout=API_TIMEOUT) as response:
                if self.token:
                    scopes = response.headers.get_all("X-OAuth-Scopes")
                    if not scopes or any(scope.strip() for scope in scopes):
                        raise ValueError("无法确认 GitHub token 只读公开数据，请使用无权限范围的 classic token")
                body = response.read(MAX_API_BYTES + 1)
                headers = response.headers
        except HTTPError as exc:
            with exc:
                if exc.code == 403:
                    try:
                        limited = b"rate limit" in exc.read(8192).lower()
                    except (OSError, http.client.HTTPException):
                        limited = False
                else:
                    limited = False
                if exc.code == 429 or exc.code == 403 and (
                    limited or exc.headers.get("X-RateLimit-Remaining") == "0"
                    or exc.headers.get("Retry-After")
                ):
                    delay = rate_limit_delay(exc.headers)
                    self.pace(time.time() + delay)
                    raise RateLimited(delay, until=self.next_request) from None
                if missing is not None and exc.code in missing:
                    message = missing[exc.code]
                    if message is None:
                        return None, exc.headers
                    raise ValueError(message) from None
                if exc.code == 401:
                    raise ValueError("GitHub token 无效或已过期") from None
                raise ValueError(f"GitHub API 请求失败（HTTP {exc.code}）") from None
        except (OSError, http.client.HTTPException):
            raise ValueError("连接 GitHub API 失败或超时，请稍后重试") from None
        if len(body) > MAX_API_BYTES:
            raise ValueError("GitHub API 单页响应超过快照生成上限")
        # Preserve a reserve near exhaustion; allow short turns while the core bucket has headroom.
        remaining = headers.get("X-RateLimit-Remaining", "")
        reset = headers.get("X-RateLimit-Reset", "")
        if remaining.isdecimal() and reset.isdecimal() and len(reset) < 12:
            delay = (int(reset) - time.time()) / max(1, int(remaining))
            limit = headers.get("X-RateLimit-Limit", "")
            if (headers.get("X-RateLimit-Resource") == "core" and limit.isdecimal()
                    and int(remaining) > max(2, math.ceil(int(limit) * 0.1))):
                delay = min(delay, 2)
            if delay > 0:
                self.pace(time.time() + max(1, delay))
        if cache_file is not None:
            links = headers.get_all("Link", [])
            payload = json.dumps({"body": base64.b64encode(body).decode("ascii"), "links": links})
            size = sum(file.stat().st_size for file in self.cache_dir.glob("*.json"))
            if size + len(payload.encode("utf-8")) > MAX_CACHE_BYTES:
                raise ValueError("GitHub API cache exceeds the snapshot size limit")
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.cache_dir,
                                             prefix=".api-", delete=False) as temporary:
                try:
                    temporary.write(payload)
                    temporary.flush()
                    os.replace(temporary.name, cache_file)
                finally:
                    Path(temporary.name).unlink(missing_ok=True)
        return body, headers

    def object(self, path, **options):
        body, _ = self.request(path, **options)
        return None if body is None else decode_json(body, dict)

    def pages(self, path, progress, label, max_pages, *, params=None, missing=None):
        cursor = {"page": "1"}
        seen = set()
        for page in range(1, max_pages + 1):
            progress(f"{label}（第 {page} 页）")
            seen.add(tuple(cursor.items()))
            query = {**(params or {}), "per_page": PAGE_SIZE, **cursor}
            body, headers = self.request(path, params=query, missing=missing)
            rows = decode_json(body, list)
            if len(rows) > PAGE_SIZE:
                raise ValueError("GitHub API 返回了超出分页上限的数据")
            yield rows
            next_page = NEXT_PAGE.search(", ".join(headers.get_all("Link", [])))
            if next_page is None:
                return
            # Carry only pagination parameters into the original endpoint and pinned SHA.
            try:
                following = parse_qs(urlsplit(next_page[1]).query, max_num_fields=32)
            except ValueError:
                raise ValueError("GitHub API 返回了无效的分页链接") from None
            cursor = {key: values[0] for key in ("page", "after")
                      if len(values := following.get(key, [])) == 1}
            if not cursor or tuple(cursor.items()) in seen:
                raise ValueError("GitHub API 返回了无效或重复的分页位置")
        raise ValueError(f"{label}超过上限（{max_pages * PAGE_SIZE:,} 条），无法生成完整快照")


def decode_json(body, expected):
    try:
        value = json.loads(body)
    except (ValueError, RecursionError):
        raise ValueError("GitHub API 返回了无法读取的 JSON") from None
    if not isinstance(value, expected):
        raise ValueError("GitHub API 返回了意外的数据格式")
    return value


def public_label(value, limit):
    # Ref names and release tags can contain the same personal data as Git names.
    if not isinstance(value, str) or "@" in value:
        return ""
    return " ".join(CONTROL.sub(" ", value).split())[:limit]


def github_date(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            return int(parsed.timestamp())
    except (AttributeError, ValueError, OverflowError, OSError):
        pass
    raise ValueError("GitHub API 返回了无效的时间")


def account_id(account):
    value = account.get("id") if isinstance(account, dict) else None
    return value if type(value) is int and 0 < value < 10**19 else None


def valid_login(value):
    return value if isinstance(value, str) and LOGIN.fullmatch(value) else ""


def valid_sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def coauthors(message):
    if not isinstance(message, str):
        raise ValueError("GitHub API 返回了无效的提交消息")
    # Read the final, blank-line separated trailer block, including folded values.
    blocks = TRAILER_BREAK.split(message.rstrip())
    if len(blocks) < 2:
        return []
    trailers = []
    for line in blocks[-1].splitlines():
        if line.startswith((" ", "\t")) and trailers:
            trailers[-1][1].append(line.strip())
            continue
        match = TRAILER.fullmatch(line)
        if not match:
            return []
        trailers.append((match[1].casefold(), [match[2]]))
    contacts = []
    for key, parts in trailers:
        if key == "co-authored-by" and (match := CONTACT.fullmatch(" ".join(parts).strip())):
            contacts.append(match.groups())
    return contacts


@dataclass(frozen=True, slots=True)
class Credit:
    name: str
    email: str
    id: int | None
    login: str
    bot: bool


def credit(name, email, account=None):
    name = name.strip() if isinstance(name, str) else ""
    email = email.strip().casefold() if isinstance(email, str) else ""
    if len(email) > 320 or len(name) > 320:
        raise ValueError("Git 署名过长，超出快照生成上限")
    login = account.get("login") if isinstance(account, dict) else ""
    noreply = NOREPLY.fullmatch(email)
    guessed_login = noreply["login"] if noreply else email.partition("@")[0].rsplit("+", 1)[-1]
    bot = (
        isinstance(account, dict) and account.get("type") == "Bot"
        or any(
            alias.casefold() in BOTS or alias.casefold().endswith("[bot]")
            for alias in (name, login, guessed_login)
            if isinstance(alias, str)
        )
    )
    return Credit(name, email, account_id(account), valid_login(login), bot)


def history(api, path, head, progress):
    commits = []
    parents_by_sha = {}
    parent_links = 0
    credits = 0
    for page in api.pages(
        path + "/commits", progress, "正在读取提交历史", MAX_COMMITS // PAGE_SIZE,
        params={"sha": head}, missing={409: "该仓库没有可回放的提交"},
    ):
        for row in page:
            if not isinstance(row, dict) or not valid_sha(row.get("sha")):
                raise ValueError("GitHub API 返回了无效的提交 SHA")
            sha = row["sha"]
            if sha in parents_by_sha:
                continue
            parents = row.get("parents")
            if not isinstance(parents, list) or any(
                not isinstance(parent, dict) or not valid_sha(parent.get("sha")) for parent in parents
            ):
                raise ValueError("GitHub API 返回了无效的提交父节点")
            parent_links += len(parents)
            if parent_links > MAX_PARENT_LINKS:
                raise ValueError("提交的父节点关系超过快照生成上限")
            parents_by_sha[sha] = [parent["sha"] for parent in parents]
            if len(parents) > 1:
                continue
            try:
                raw = row["commit"]
                author = raw["author"]
                timestamp = github_date(raw["committer"]["date"])
                authors = [credit(author["name"], author["email"], row.get("author"))]
                authors.extend(credit(*identity) for identity in coauthors(raw["message"]))
            except (KeyError, TypeError):
                raise ValueError("GitHub API 缺少提交的署名或时间") from None
            authors = list(dict.fromkeys(authors))
            if len(authors) > MAX_AUTHORS_PER_COMMIT:
                raise ValueError("单次提交的署名人数超过快照生成上限")
            credits += len(authors)
            if credits > MAX_CREDITS:
                raise ValueError("提交署名总数超过快照生成上限")
            commits.append((timestamp, sha, authors))
    reachable = set()
    pending = [head]
    while pending:
        sha = pending.pop()
        if sha in reachable:
            continue
        if sha not in parents_by_sha:
            raise ValueError("GitHub API 返回的快照历史不完整，缺少可达提交")
        reachable.add(sha)
        pending.extend(parents_by_sha[sha])
    if len(reachable) != len(parents_by_sha):
        raise ValueError("GitHub API 返回了快照无法到达的提交")
    if not commits:
        raise ValueError("该快照没有可回放的非合并提交")
    commits.sort(key=lambda row: (row[0], row[1]))
    return commits, reachable


def collect_people(api, commits, constellation, progress):
    accounts, emails, logins = {}, {}, {}
    for _, _, (primary, *_) in commits:
        if primary.id is None:
            continue
        accounts[primary.id] = primary
        if primary.email:
            ids = emails.setdefault(primary.email, set())
            ids.add(primary.id)
        if primary.login:
            logins[primary.login.casefold()] = primary.id

    # Legacy noreply addresses carry only a login. Reuse observed identities
    # first, and look up each remaining public account at most once.
    unresolved = set()
    for _, _, authors in commits:
        for author in authors:
            if author.bot or author.id is not None or len(emails.get(author.email, ())) == 1:
                continue
            noreply = NOREPLY.fullmatch(author.email)
            if noreply and not noreply["id"] and noreply["login"] not in logins:
                unresolved.add(noreply["login"])
    if len(unresolved) > MAX_LEGACY_ACCOUNTS:
        raise ValueError("需要查询的旧式 GitHub 署名账号超过快照生成上限")
    if unresolved:
        progress("正在核对旧式 GitHub 署名账号")
    for login in sorted(unresolved):
        profile = api.object("/users/" + login, missing={301: None, 302: None, 404: None})
        user = credit("", "", profile)
        if user.id is not None:
            logins[login] = user.id
            accounts.setdefault(user.id, user)

    ids, people, avatars, events = {}, [], [], []
    collaborations = 0
    for timestamp, sha, authors in commits:
        credited = {}
        for author in authors:
            if author.bot:
                continue
            matches = emails.get(author.email, ())
            noreply = NOREPLY.fullmatch(author.email)
            github_id = author.id
            if github_id is None and len(matches) == 1:
                github_id = next(iter(matches))
            if noreply:
                if github_id is None:
                    github_id = int(noreply["id"]) if noreply["id"] else logins.get(noreply["login"])
            account = accounts.get(github_id)
            if account and account.bot:
                continue
            if github_id is not None:
                key = ("account", github_id)
            elif author.email:
                key = ("email", author.email)
            else:
                key = ("name", author.name.casefold())
            if key not in ids:
                index = len(people)
                if index >= MAX_PEOPLE:
                    raise ValueError(f"贡献者超过快照生成上限（{MAX_PEOPLE:,} 人）")
                ids[key] = index
                login = account.login if account else ""
                if not login and github_id is not None and noreply:
                    login = noreply["login"]
                label = login or public_label(author.name, 100)
                people.append([label or f"贡献者 {index + 1}", "", ""])
                avatars.append(github_id)
            credited[ids[key]] = None
        if constellation:
            count = len(credited)
            collaborations += count * (count - 1) // 2
            if collaborations > MAX_COLLABORATIONS:
                raise ValueError("共同署名关系超过星团上限，请减少历史范围或取消星团视图")
        events.append([timestamp, sha, *credited])
    if not people:
        raise ValueError("该快照没有可展示的人工贡献者")
    return people, avatars, events


def frozen_releases(api, path, reachable, progress):
    published = {}
    for page in api.pages(path + "/releases", progress, "正在读取版本记录", 5):
        for release in page:
            if not isinstance(release, dict):
                raise ValueError("GitHub API 返回了无效的版本记录")
            if release.get("draft") or release.get("prerelease") or not release.get("published_at"):
                continue
            name = release.get("tag_name")
            if not isinstance(name, str) or not name:
                raise ValueError("GitHub API 的版本记录缺少标签")
            published[name] = github_date(release["published_at"])
    if not published:
        return []
    releases = []
    for page in api.pages(path + "/tags", progress, "正在核对版本标签", 50):
        for tag in page:
            if not isinstance(tag, dict) or not isinstance(tag.get("name"), str):
                raise ValueError("GitHub API 返回了无效的版本标签")
            name = tag["name"]
            if name not in published:
                continue
            timestamp = published.pop(name)
            target = tag.get("commit")
            if not isinstance(target, dict) or not valid_sha(target.get("sha")):
                raise ValueError("GitHub API 的版本标签缺少提交 SHA")
            if target["sha"] in reachable:
                releases.append([timestamp, public_label(name, 100) or "版本"])
        if not published:
            break
    return sorted(releases)


def avatar(opener, github_id):
    request = Request(
        f"{AVATAR_HOST}/u/{github_id}?s=96",
        headers={"User-Agent": USER_AGENT},
    )
    try:
        with opener.open(request, timeout=AVATAR_TIMEOUT) as response:
            image = IMAGE_FORMATS.get(response.headers.get_content_type())
            if image is None:
                return None
            body = response.read(MAX_AVATAR_BYTES + 1)
    except HTTPError as exc:
        exc.close()
        return None
    except (OSError, http.client.HTTPException):
        return None
    suffix, signature = image
    if len(body) <= MAX_AVATAR_BYTES and body.startswith(signature):
        if suffix != ".webp" or body[8:12] == b"WEBP":
            return suffix, body
    return None


def save_avatars(site, github_ids, people, owner_id):
    opener = build_opener(NoRedirects())
    directory = site / "avatars"
    directory.mkdir()
    deadline = time.monotonic() + AVATAR_SECONDS
    owner_image = avatar(opener, owner_id) if owner_id is not None else None

    def save(entry):
        index, github_id = entry
        if github_id is None:
            return ""
        image = owner_image if github_id == owner_id else None
        if image is None and time.monotonic() < deadline:
            image = avatar(opener, github_id)
        if image is None:
            return ""
        suffix, body = image
        filename = f"{index}{suffix}"
        (directory / filename).write_bytes(body)
        return "avatars/" + filename

    with ThreadPoolExecutor(max_workers=8) as workers:
        for person, picture in zip(people, workers.map(save, enumerate(github_ids)), strict=True):
            person[1] = picture
    mark = "data:image/svg+xml;base64," + base64.b64encode(DEFAULT_MARK).decode("ascii")
    if owner_image:
        extension, body = owner_image
        mime = next(mime for mime, (suffix, _) in IMAGE_FORMATS.items() if suffix == extension)
        return f"data:{mime};base64," + base64.b64encode(body).decode("ascii"), mark
    return mark, mark


def view_html(template, entry, selected):
    prefix = "../" if "/" in entry else ""
    excluded = {prefix + path for effect, (_, path, _) in VIEWS.items() if effect not in selected}

    def nav(match):
        links = [link[0] for link in LINK.finditer(match[2]) if link[1] not in excluded]
        if not links:
            return ""
        separator = " · " if " · " in match[2] else ""
        return match[1] + separator.join(links) + match[3]

    template = NAV.sub(nav, template)
    return LINK.sub(lambda match: "" if match[1] in excluded else match[0], template)


def write_js(path, variable, value):
    data = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    path.write_text(f"window.{variable} = {data};\n", encoding="utf-8")


def package(site, selected, project, data):
    for effect, (source, entry, assets) in VIEWS.items():
        if effect not in selected:
            continue
        page = site / entry
        page.parent.mkdir(exist_ok=True)
        page.write_text(
            view_html((source / entry).read_text(encoding="utf-8"), entry, selected),
            encoding="utf-8",
        )
        for asset in assets:
            shutil.copyfile(source / asset, site / asset)
    shutil.copyfile(DIST / "LICENSE.txt", site / "LICENSE.txt")
    write_js(site / "project.js", "replayProject", project)
    write_js(site / "data.js", "contributorReplay", data)


def public_repository(api, repo):
    metadata = api.object(
        "/repos/" + repo,
        missing={301: "请使用仓库当前的 GitHub OWNER/REPO", 404: "GitHub 公开仓库不存在"},
    )
    canonical = metadata.get("full_name")
    if (
        metadata.get("private") is not False or metadata.get("visibility") != "public"
        or not isinstance(canonical, str) or canonical.casefold() != repo.casefold()
    ):
        raise ValueError("只能为公开的 GitHub 仓库生成快照，请检查仓库全名")
    return metadata


def generate(
    repo: str, ref: str, effects: list[str], output: Path, progress: Callable[[str], None],
    cache_dir: Path | None = None, cooldown_file: Path | None = None,
) -> dict:
    """Publish the requested static views into a fresh path in the caller's staging area."""
    if not REPO.fullmatch(repo) or repo.split("/")[1] in {".", ".."}:
        raise ValueError("仓库格式应为 GitHub OWNER/REPO")
    if CONTROL.search(ref) or len(ref) > 255 or ref.strip() in {".", ".."}:
        raise ValueError("GitHub 分支、标签或提交 SHA 无效")
    selected = set(effects)
    if not selected or selected.difference(VIEWS):
        raise ValueError("请选择有效的回放视图")
    if output.exists() or output.is_symlink() or not output.parent.is_dir():
        raise ValueError("输出路径必须位于已有的暂存目录内，且尚不存在")

    progress("正在确认公开仓库与快照")
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
    api = GitHub(cache_dir, cooldown_file)
    metadata = public_repository(api, repo)
    canonical = metadata["full_name"]
    path = "/repos/" + canonical
    requested_ref = ref.strip()
    resolved_ref = requested_ref or metadata.get("default_branch")
    if not isinstance(resolved_ref, str) or not resolved_ref:
        raise ValueError("GitHub 仓库没有可回放的默认分支")
    lookup = resolved_ref if requested_ref else "heads/" + resolved_ref
    if lookup.startswith(("refs/heads/", "refs/tags/")):
        lookup = lookup.removeprefix("refs/")
    body, _ = api.request(
        path + "/commits/" + quote(lookup, safe=""),
        accept="application/vnd.github.sha",
        missing={404: "GitHub 分支、标签或提交不存在", 409: "该仓库没有可回放的提交",
                 422: "GitHub 分支、标签或提交 SHA 无效"},
    )
    head = body.decode("ascii", errors="replace").strip()
    if not valid_sha(head):
        raise ValueError("GitHub API 未返回有效的快照提交 SHA")
    display_ref = public_label(resolved_ref, 255) or head

    commits, reachable = history(api, path, head, progress)
    if "ecg" in selected:
        start, end = commits[0][0], commits[-1][0]
        if end // 86400 - start // 86400 > MAX_ECG_DAYS or start < MIN_ECG_TIME:
            raise ValueError("提交时间超出心电图支持范围，请选择较短的历史或取消心电图视图")
    progress("正在整理贡献者署名")
    people, github_ids, events = collect_people(api, commits, "constellation" in selected, progress)
    releases = frozen_releases(api, path, reachable, progress)
    data = {"head": head, "releases": releases, "p": people, "commits": events}

    with tempfile.TemporaryDirectory(prefix=".snapshot-", dir=output.parent) as staging:
        site = Path(staging) / "site"
        site.mkdir()
        progress("正在保存头像")
        logo, outline = save_avatars(site, github_ids, people, account_id(metadata.get("owner")))
        project = {
            "name": canonical, "github": canonical, "ref": display_ref,
            "hasECG": "ecg" in selected, "hasConstellation": "constellation" in selected,
            "logo": logo, "outlineLogo": outline,
            "method": "从固定快照沿所有父提交回溯，按 Git 提交者时间（UTC）及 SHA 播放非合并提交。"
                      "作者和共同署名按可识别的 GitHub 账号或 Git 身份合并，每次提交每人只计一次。"
                      "已识别的机器人不占头像点。",
            "milestones": "首次贡献时稍作停留，跳过没有提交的日期。"
                          + ("版本刻度采用快照可达标签的正式发布日期。" if releases else ""),
        }
        progress("正在打包所选视图")
        package(site, selected, project, data)
        if output.exists() or output.is_symlink():
            raise ValueError("输出路径已存在，请使用新的暂存路径")
        site.rename(output)
    return {"repo": canonical, "ref": display_ref, "head": head,
            "people": len(people), "commits": len(events)}
