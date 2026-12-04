#!/usr/bin/env python3
"""Build a standalone contributor replay from a local Git checkout."""
import argparse
import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "dist"
EXAMPLE = ROOT / "examples" / "hertzbeat"
IDENTITY = re.compile(r"([^<>\r\n]*)<([^<>\r\n]+)>")
IMAGE_TYPES = {".png": "image/png", ".svg": "image/svg+xml", ".webp": "image/webp"}
BOTS = {"web-flow", "copilot", "claude", "actions-user", "dromara-robot"}


def git(checkout, *args, stdin=None):
    return subprocess.run(
        ["git", "-C", str(checkout), *args], input=stdin, stdout=subprocess.PIPE,
        check=True, text=True, encoding="utf-8", errors="replace",
    ).stdout


def history(checkout, ref):
    if git(checkout, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise ValueError("请先用 git fetch --unshallow 补全历史")
    head = git(checkout, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip()
    fmt = "%H%x00%ct%x00%an%x00%ae%x00%(trailers:key=Co-authored-by,valueonly,unfold,separator=%x0a)"
    raw = git(checkout, "log", "-z", "--no-merges", "--no-show-signature", "--format=" + fmt, head, "--")
    fields = raw.removesuffix("\0").split("\0") if raw else []
    commits = []
    for pos in range(0, len(fields), 5):
        sha, timestamp, name, email, trailers = fields[pos:pos + 5]
        authors = [f"{name} <{email}>", *trailers.splitlines()]
        authors = [entry.strip() for entry in authors if IDENTITY.fullmatch(entry.strip())]
        commits.append((int(timestamp), sha, authors))
    if not commits:
        raise ValueError("该快照没有可回放的非合并提交")
    return head, sorted(commits)


def dataset(checkout, head, commits, avatars, out):
    contacts = sorted({entry for _, _, authors in commits for entry in authors})
    canonical = {}
    if contacts:
        mapped = git(checkout, "check-mailmap", "--stdin", stdin="\n".join(contacts) + "\n")
        canonical = dict(zip(contacts, mapped.splitlines(), strict=True))
    ids, people, events = {}, [], []
    for timestamp, sha, authors in commits:
        credit = {}
        for author in authors:
            name, email = IDENTITY.fullmatch(canonical[author]).groups()
            email, name = email.strip().casefold(), name.strip()
            login = email.split("@", 1)[0].split("+")[-1]
            if any(s.endswith("[bot]") or s in BOTS for s in (name.casefold(), login)):
                continue
            if email not in ids:
                index = ids[email] = len(people)
                picture = ""
                if email in avatars:
                    src = avatars[email]
                    if src.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                        raise ValueError("头像文件须使用 PNG、JPEG 或 WebP 格式")
                    picture = f"avatars/{index}{src.suffix.lower()}"
                    (out / "avatars").mkdir(exist_ok=True)
                    shutil.copyfile(src, out / picture)
                label = name if name and "@" not in name else f"贡献者 {index + 1}"
                people.append([label, picture, ""])
            credit[ids[email]] = None
        events.append([timestamp, sha, *credit])
    if not people:
        raise ValueError("该快照没有可展示的人工贡献者")
    return {"head": head, "releases": [], "p": people, "commits": events}


def write_js(path, variable, value):
    path.write_text("window." + variable + " = " + json.dumps(
        value, ensure_ascii=False, separators=(",", ":")
    ) + ";\n", encoding="utf-8")


def build(args):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.github, re.ASCII) or any(
        part in {".", ".."} for part in args.github.split("/")
    ):
        raise ValueError("--github 需要 OWNER/REPO")
    out = args.out.absolute()
    if out.exists() or out.is_symlink():
        raise ValueError("--out 需要一个尚不存在的目录")
    media = IMAGE_TYPES.get(args.logo.suffix.lower())
    if not media:
        raise ValueError("--logo 支持透明 SVG、PNG 和 WebP")
    logo = base64.b64encode(args.logo.read_bytes()).decode("ascii")
    head, commits = history(args.checkout, args.ref)
    avatars = {}
    if args.avatars:
        mapping = json.loads(args.avatars.read_text(encoding="utf-8"))
        avatars = {k.strip().casefold(): args.avatars.parent / v for k, v in mapping.items()}
    project = {
        "name": args.name or args.github, "github": args.github, "ref": args.ref,
        "hasECG": True, "hasConstellation": True,
        "logo": f"data:{media};base64,{logo}",
        "method": "沿快照的所有父提交回溯，按提交者时间（UTC）播放非合并提交。"
                  "作者及 Co-authored-by 共同作者按 .mailmap 规范化后的邮箱合并，每次提交每人只计一次。"
                  "已识别的机器人不占头像点。",
        "milestones": "按提交推进，首次贡献时稍作停留，跳过没有提交的日期。",
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as staging:
        site = Path(staging) / "site"
        site.mkdir()
        data = dataset(args.checkout, head, commits, avatars, site)
        for file in ["index.html", "replay.js", "music.js", "style.css", "LICENSE.txt"]:
            shutil.copyfile(TEMPLATE / file, site / file)
        for directory, assets in [
            ("ecg", ["index.html", "ecg.css", "ecg.js", "score.js"]),
            ("constellation", ["index.html", "stars.css", "stars.js"]),
        ]:
            (site / directory).mkdir()
            for file in assets:
                shutil.copyfile(EXAMPLE / directory / file, site / directory / file)
        write_js(site / "data.js", "contributorReplay", data)
        write_js(site / "project.js", "replayProject", project)
        site.rename(out)
    print(f"{out / 'index.html'} · {len(data['p'])} 位贡献者 · {len(commits)} 次提交")
    print(f"贡献心电图  {out / 'ecg' / 'index.html'}")
    print(f"贡献者星团  {out / 'constellation' / 'index.html'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True, help="完整 Git 工作区")
    parser.add_argument("--ref", default="HEAD", help="分支、标签或提交 SHA")
    parser.add_argument("--github", required=True, help="GitHub OWNER/REPO")
    parser.add_argument("--name", help="页面显示名称")
    parser.add_argument("--logo", type=Path, required=True, help="有透明背景的项目图标")
    parser.add_argument("--avatars", type=Path, help="规范化邮箱到本地头像路径的 JSON 映射")
    parser.add_argument("--out", type=Path, required=True, help="新建的静态站点目录")
    try:
        build(parser.parse_args())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
