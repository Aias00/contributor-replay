"""Exercise rate-aware requests and durable job resumption without network access."""

import io
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate
import server


class Response:
    def __init__(self, body, headers):
        self.body = body
        self.headers = headers

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def read(self, size):
        return self.body[:size]


class FakeOpener:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = 0

    def open(self, request, timeout):
        self.calls += 1
        value = next(self.responses)
        if isinstance(value, Exception):
            raise value
        return value


class GitHubRateTests(unittest.TestCase):
    def test_paces_requests_and_reuses_pages_after_restart(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"STUDIO_GITHUB_TOKEN": ""}):
            cache = Path(directory)
            cooldown = cache / "next-request"
            headers = Message()
            headers["X-RateLimit-Remaining"] = "2"
            headers["X-RateLimit-Reset"] = str(int(time.time()) + 120)
            headers["Link"] = '<https://api.github.com/repos/a/b/commits?page=2>; rel="next"'
            opener = FakeOpener([Response(b"[]", headers), Response(b"[]", Message())])
            api = generate.GitHub(cache, cooldown)
            api.opener = opener
            pages = api.pages("/repos/a/b/commits", lambda _: None, "history", 2)
            self.assertEqual(next(pages), [])
            with self.assertRaises(generate.RateLimited) as caught:
                next(pages)
            self.assertGreaterEqual(caught.exception.retry_at, time.time() + 55)
            self.assertEqual(opener.calls, 1)

            another_job = generate.GitHub(cooldown_file=cooldown)
            another_job.opener = opener
            with self.assertRaises(generate.RateLimited):
                another_job.request("/repos/other/project")
            self.assertEqual(opener.calls, 1)

            cooldown.write_text("0", encoding="ascii")
            resumed = generate.GitHub(cache, cooldown)
            resumed.opener = opener
            self.assertEqual(list(resumed.pages("/repos/a/b/commits", lambda _: None, "history", 2)),
                             [[], []])
            self.assertEqual(opener.calls, 2)

    def test_retry_after_on_http_error(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"STUDIO_GITHUB_TOKEN": ""}):
            cooldown = Path(directory) / "next-request"
            api = generate.GitHub(cooldown_file=cooldown)
            headers = Message()
            headers["Retry-After"] = "7"
            error = HTTPError("https://api.github.com/x", 429, "limited", headers, io.BytesIO(b""))
            api.opener = FakeOpener([error])
            with self.assertRaises(generate.RateLimited) as caught:
                api.request("/x")
            self.assertGreaterEqual(caught.exception.retry_at, time.time() + 6)
            self.assertGreater(int(cooldown.read_text(encoding="ascii")), time.time())


    def test_primary_limit_uses_reset_time(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"STUDIO_GITHUB_TOKEN": ""}):
            cooldown = Path(directory) / "next-request"
            api = generate.GitHub(cooldown_file=cooldown)
            headers = Message()
            headers["X-RateLimit-Remaining"] = "0"
            headers["X-RateLimit-Reset"] = str(int(time.time()) + 2282)
            error = HTTPError("https://api.github.com/x", 403, "limited", headers, io.BytesIO(b""))
            api.opener = FakeOpener([error])
            with self.assertRaises(generate.RateLimited) as caught:
                api.request("/x")
            self.assertGreaterEqual(caught.exception.retry_at, time.time() + 2280)
            self.assertGreater(int(cooldown.read_text(encoding="ascii")), time.time() + 2280)


class DurableJobTests(unittest.TestCase):
    def test_schema_upgrade_and_resumption(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            with patch.object(server, "STATE", state), patch.object(server, "WORKS", state / "works"), \
                    patch.object(server, "STAGING", state / "staging"):
                with sqlite3.connect(state / "studio.sqlite3") as conn:
                    conn.execute("""CREATE TABLE works (id TEXT PRIMARY KEY, repo TEXT NOT NULL,
                        ref TEXT NOT NULL, effects TEXT NOT NULL, status TEXT NOT NULL,
                        message TEXT NOT NULL, created INTEGER NOT NULL, head TEXT,
                        people INTEGER, commits INTEGER, requester TEXT NOT NULL DEFAULT '')""")
                server.init()
                job = server.submit({"repo": "a/b", "effects": ["avatar"]}, "client")
                calls = []

                def paused(repo, ref, effects, site, progress, cache_dir, cooldown_file):
                    calls.append(cache_dir)
                    cache_dir.mkdir()
                    (cache_dir / "page.json").write_text("cached", encoding="utf-8")
                    raise generate.RateLimited(30)

                with patch.object(server, "generate", paused):
                    server.complete(server.claim())
                with server.db() as conn:
                    pending = conn.execute("SELECT status,retry_at FROM works WHERE id=?", (job["id"],)).fetchone()
                self.assertEqual(pending["status"], "queued")
                self.assertGreater(pending["retry_at"], time.time())
                self.assertIsNone(server.claim())
                self.assertTrue((calls[0] / "page.json").exists())
                server.init()  # A restart must keep the delayed task and its cache.
                with server.db() as conn:
                    conn.execute("UPDATE works SET retry_at=0 WHERE id=?", (job["id"],))

                def succeeded(repo, ref, effects, site, progress, cache_dir, cooldown_file):
                    self.assertEqual((cache_dir / "page.json").read_text(encoding="utf-8"), "cached")
                    site.mkdir()
                    return {"repo": repo, "ref": ref, "head": "a" * 40, "people": 1, "commits": 1}

                with patch.object(server, "generate", succeeded):
                    server.complete(server.claim())
                with server.db() as conn:
                    self.assertEqual(conn.execute("SELECT status FROM works WHERE id=?", (job["id"],))
                                     .fetchone()[0], "ready")
                self.assertFalse((state / "staging" / job["id"]).exists())
                self.assertTrue((state / "works" / job["id"] / "snapshot.json").exists())


if __name__ == "__main__":
    unittest.main()
