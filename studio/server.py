"""Durable, single-worker replay studio, served behind the site's reverse proxy."""
import argparse
import hashlib
import json
import logging
import mimetypes
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from generate import RateLimited, generate
from example import seed
from annual_calendar import generate_annual, normalize_profile, normalize_year
from annual_report import generate_report
from repo_report import generate_repo_report


ROOT = Path(__file__).resolve().parent
STATE = Path(os.environ.get("REPLAY_STATE", "/var/lib/contributor-replay"))
WORKS = STATE / "works"
STAGING = STATE / "staging"
MODES = ("avatar", "ecg", "constellation")
IDENT = re.compile(r"[a-f0-9]{32}")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")
WAKE = threading.Event()


@contextmanager
def db():
    conn = sqlite3.connect(STATE / "studio.sqlite3", timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    for path in (STATE, WORKS, STAGING):
        path.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""CREATE TABLE IF NOT EXISTS works (
            id TEXT PRIMARY KEY, repo TEXT NOT NULL, ref TEXT NOT NULL, effects TEXT NOT NULL,
            status TEXT NOT NULL, message TEXT NOT NULL, created INTEGER NOT NULL,
            head TEXT, people INTEGER, commits INTEGER, requester TEXT NOT NULL DEFAULT '',
            retry_at INTEGER NOT NULL DEFAULT 0)""")
        if "retry_at" not in {row[1] for row in conn.execute("PRAGMA table_info(works)")}:
            conn.execute("ALTER TABLE works ADD COLUMN retry_at INTEGER NOT NULL DEFAULT 0")
        columns = {row[1] for row in conn.execute("PRAGMA table_info(works)")}
        for name, definition in (("kind", "TEXT NOT NULL DEFAULT 'repo'"), ("total", "INTEGER"),
                                 ("active_days", "INTEGER"), ("longest_streak", "INTEGER"),
                                 ("last_page_at", "REAL NOT NULL DEFAULT 0")):
            if name not in columns:
                conn.execute(f"ALTER TABLE works ADD COLUMN {name} {definition}")
        conn.execute("CREATE INDEX IF NOT EXISTS works_created ON works(created DESC,id DESC)")
        conn.execute("UPDATE works SET status='queued',message='服务已恢复，即将继续生成' WHERE status='running'")


def public(row):
    result = dict(row)
    result.pop("requester", None)
    result.pop("last_page_at", None)
    result["effects"] = json.loads(result["effects"])
    if result["status"] in ("queued", "running"):
        result["message"] = "生成中"
    if result["kind"] in ("annual", "report"):
        result["login"] = result.pop("repo")
        result["year"] = int(result.pop("ref"))
        for key in ("people", "commits", "head"):
            result.pop(key)
    else:
        for key in ("total", "active_days", "longest_streak"):
            result.pop(key)
        if result["kind"] == "repo-report":
            result["year"] = int(result.pop("ref"))
    return result


def normalize(payload):
    if not isinstance(payload, dict):
        raise ValueError("请提供 GitHub 仓库地址")
    kind = payload.get("kind", "repo")
    if kind in ("annual", "report"):
        login, year = normalize_profile(payload.get("login"), payload.get("year"))
        return kind, login, str(year), json.dumps(["report"] if kind == "report" else ["calendar", "terrain"])
    if kind not in ("repo", "repo-report"):
        raise ValueError("作品类型无效")
    value = payload.get("repo")
    if not isinstance(value, str):
        raise ValueError("请输入 GitHub 仓库名或 HTTPS 地址")
    repo = value.strip().rstrip("/")
    if repo.startswith("https://github.com/"):
        repo = repo[len("https://github.com/"):]
    repo = repo.removesuffix(".git")
    if not REPO.fullmatch(repo) or repo.split("/")[1] in (".", ".."):
        raise ValueError("请使用 owner/repo 或 https://github.com/owner/repo")
    if kind == "repo-report":
        return kind, repo.lower(), str(normalize_year(payload.get("year"))), json.dumps(["repo-report"])
    ref = payload.get("ref", "")
    if not isinstance(ref, str):
        raise ValueError("无效的分支名")
    ref = ref.strip()
    if (len(ref) > 200 or any(ord(c) < 32 or ord(c) == 127 for c in ref)
            or any(c in ref for c in ("..", "@{", "?", "#", "\\", " ", "~", "^", ":", "*", "["))
            or ref.startswith(("-", "/")) or ref.endswith(("/", "."))):
        raise ValueError("请填写分支名或提交 SHA，留空使用默认分支")
    choices = payload.get("effects", list(MODES))
    if not isinstance(choices, list) or not choices or any(c not in MODES for c in choices):
        raise ValueError("请至少选择一种动画")
    return kind, repo.lower(), ref, json.dumps([m for m in MODES if m in choices])


class Busy(Exception):
    pass


def submit(payload, client):
    kind, repo, ref, effects = normalize(payload)
    now = int(time.time())
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("""SELECT * FROM works WHERE kind=? AND repo=? AND ref=? AND effects=?
            AND status IN ('queued','running') ORDER BY created DESC LIMIT 1""", (kind, repo, ref, effects)).fetchone()
        if existing:
            return public(existing)
        waiting = conn.execute("SELECT count(*) FROM works WHERE status IN ('queued','running')").fetchone()[0]
        recent = conn.execute("SELECT count(*) FROM works WHERE requester=? AND created>?", (client, now-3600)).fetchone()[0]
        if waiting >= 10 or recent >= 10:
            raise Busy("当前生成任务较多，请稍后再试。已保存的作品可以继续打开。")
        if shutil.disk_usage(STATE).free < 512 * 1024**2:
            raise Busy("服务器可用空间不足，请稍后再试。")
        ident = uuid.uuid4().hex
        conn.execute("""INSERT INTO works(id,kind,repo,ref,effects,status,message,created,requester)
                     VALUES(?,?,?,?,?,'queued','已加入生成队列',?,?)""", (ident, kind, repo, ref, effects, now, client))
        result = public(conn.execute("SELECT * FROM works WHERE id=?", (ident,)).fetchone())
    WAKE.set()
    return result


def claim():
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("""SELECT * FROM works WHERE status='queued' AND retry_at<=?
                           ORDER BY max(created,last_page_at),created,id LIMIT 1""",
                           (int(time.time()),)).fetchone()
        if row:
            conn.execute("UPDATE works SET status='running',message='正在获取贡献数据' WHERE id=?", (row["id"],))
            return public(row)


def complete(job):
    ident = job["id"]
    final = WORKS / ident
    staging = STAGING / ident

    def progress(message):
        with db() as conn:
            conn.execute("UPDATE works SET message=? WHERE id=?", (message[:300], ident))

    deferred = False
    try:
        if not final.exists():
            staging.mkdir(exist_ok=True)
            site = staging / "site"
            if site.exists():
                shutil.rmtree(site)
            if job["kind"] == "report":
                meta = generate_report(job["login"], job["year"], site, progress, staging=staging,
                                       cooldown_file=STATE / "github-search-next-request")
            elif job["kind"] == "repo-report":
                meta = generate_repo_report(job, site, staging, STATE, progress)
            elif job["kind"] == "annual":
                meta = generate_annual(job["login"], job["year"], site, progress)
            else:
                meta = generate(job["repo"], job["ref"], job["effects"], site, progress,
                                cache_dir=staging / "api-cache", cooldown_file=STATE / "github-next-request")
            (site / "snapshot.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            site.rename(final)
        meta = json.loads((final / "snapshot.json").read_text(encoding="utf-8"))
        with db() as conn:
            if job["kind"] in ("annual", "report"):
                conn.execute("""UPDATE works SET status='ready',message='已保存',total=?,active_days=?,
                    longest_streak=? WHERE id=?""", (meta["total"], meta["active_days"], meta["longest_streak"], ident))
            else:
                conn.execute("""UPDATE works SET status='ready',message='已保存',repo=?,ref=?,head=?,people=?,commits=?
                    WHERE id=?""", (meta["repo"], meta["ref"], meta["head"], meta["people"], meta["commits"], ident))
    except RateLimited as exc:
        # New pages are atomically installed in this directory. Reading cached pages or
        # hitting the shared cooldown again does not advance its modification time.
        cache = staging / "api-cache"
        last_page_at = cache.stat().st_mtime if cache.is_dir() else 0
        with db() as conn:
            conn.execute("""UPDATE works SET status='queued',retry_at=?,message=?,
                last_page_at=max(last_page_at,?) WHERE id=?""",
                         (exc.retry_at, str(exc)[:300], last_page_at, ident))
        deferred = True
    except Exception as exc:
        if isinstance(exc, (ValueError, RuntimeError)):
            message = str(exc)[:300]
        else:
            message = "生成未完成，请稍后重试。"
            logging.exception("Generation failed for %s", ident)
        with db() as conn:
            conn.execute("UPDATE works SET status='failed',message=? WHERE id=?", (message, ident))
    finally:
        if staging.exists() and not deferred:
            shutil.rmtree(staging)


def worker():
    while True:
        try:
            WAKE.clear()
            job = claim()
            if job:
                complete(job)
                continue
            with db() as conn:
                next_due = conn.execute("SELECT min(retry_at) FROM works WHERE status='queued'").fetchone()[0]
            WAKE.wait(8 if next_due is None else max(0, min(8, next_due - time.time())))
        except Exception:
            logging.exception("Worker loop")
            time.sleep(3)


def response(start, status, data, headers=()):
    body = json.dumps(data, ensure_ascii=False).encode()
    start(status, [("Content-Type","application/json; charset=utf-8"), ("Content-Length",str(len(body))),
                   ("Cache-Control","no-store"), ("X-Content-Type-Options","nosniff"), *headers])
    return [body]


def file_response(env, start, root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        return response(start, "404 Not Found", {"error":"文件不存在"})
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    start("200 OK", [("Content-Type",mime), ("Content-Length",str(path.stat().st_size)),
                     ("Cache-Control","public, max-age=86400" if root.parent == WORKS else "no-cache"),
                     ("X-Content-Type-Options","nosniff"), ("Referrer-Policy","strict-origin-when-cross-origin")])
    if env["REQUEST_METHOD"] == "HEAD":
        return []
    handle = path.open("rb")
    return env["wsgi.file_wrapper"](handle, 65536)


def app(env, start):
    path = env["PATH_INFO"]
    method = env["REQUEST_METHOD"]
    try:
        if path == "/api/works" and method == "POST":
            if env.get("CONTENT_TYPE", "").split(";")[0].strip() != "application/json":
                return response(start,"415 Unsupported Media Type",{"error":"请求须使用 JSON"})
            length = int(env.get("CONTENT_LENGTH") or 0)
            if not (0 < length <= 4096):
                return response(start,"413 Payload Too Large",{"error":"请求大小不正确"})
            client = env.get("HTTP_X_REPLAY_CLIENT") or env.get("REMOTE_ADDR", "")
            key = hashlib.sha256((time.strftime("%Y-%m-%d",time.gmtime())+client).encode()).hexdigest()
            job = submit(json.loads(env["wsgi.input"].read(length)), key)
            return response(start,"202 Accepted",job)
        if method not in ("GET","HEAD"):
            return response(start,"405 Method Not Allowed",{"error":"不支持此操作"})
        if path == "/api/works":
            args = parse_qs(env.get("QUERY_STRING",""))
            offset = min(1000000,max(0,int(args.get("offset",["0"])[0])))
            with db() as conn:
                rows = conn.execute("""SELECT * FROM works WHERE status='ready'
                    ORDER BY created DESC,id DESC LIMIT 13 OFFSET ?""", (offset,)).fetchall()
            return response(start,"200 OK",{"items":[public(row) for row in rows[:12]],"more":len(rows)>12})
        if path.startswith("/api/works/") and IDENT.fullmatch(path[11:]):
            with db() as conn:
                row = conn.execute("SELECT * FROM works WHERE id=?",(path[11:],)).fetchone()
            if row:
                return response(start,"200 OK",public(row))
        if path.startswith("/works/"):
            parts = path[7:].split("/",1)
            if len(parts) == 2 and IDENT.fullmatch(parts[0]):
                name = parts[1] if parts[1] and not parts[1].endswith("/") else parts[1]+"index.html"
                return file_response(env,start,WORKS/parts[0],name)
        if path == "/preview-data.json":
            return file_response(env,start,STATE,"preview-data.json")
        if path in ("/","/index.html","/studio.css","/studio.js","/preview.js"):
            return file_response(env,start,ROOT/"static",path.lstrip("/") or "index.html")
        return response(start,"404 Not Found",{"error":"未找到作品或页面"})
    except Busy as exc:
        return response(start,"429 Too Many Requests",{"error":str(exc)})
    except (ValueError,UnicodeError) as exc:
        return response(start,"400 Bad Request",{"error":str(exc)[:180]})
    except Exception:
        logging.exception("Request failed")
        return response(start,"500 Internal Server Error",{"error":"服务暂时不可用"})


if __name__ == "__main__":
    from waitress import serve
    parser = argparse.ArgumentParser()
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",default=19873,type=int)
    args = parser.parse_args()
    init()
    seed(STATE, db)
    threading.Thread(target=worker, name="generator", daemon=True).start()
    serve(app,host=args.host,port=args.port,threads=6,max_request_body_size=4096,channel_timeout=45)
