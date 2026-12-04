"""Import the bundled snapshots and derive the homepage preview from HertzBeat."""
import collections
import datetime
import itertools
import json
import re
import shutil
import time
import uuid
from pathlib import Path


def import_site(state, db, source, repo, effects):
    # Both inputs are shipped player fixtures. The original ShenYu fixture used
    # unquoted top-level keys and a trailing comma when assigning its JS object.
    raw = (source/"data.js").read_text().partition("window.contributorReplay = ")[2].strip().removesuffix(";")
    raw = re.sub(r"^  (head|releases|p|commits):", r'  "\1":', raw, flags=re.MULTILINE)
    data = json.loads(raw.replace(",\n}", "\n}"))
    head = data["head"]
    ident = uuid.uuid5(uuid.NAMESPACE_URL, f"https://github.com/{repo}/commit/{head}").hex
    final = state / "works" / ident
    meta = dict(repo=repo, ref="master", head=head, people=len(data["p"]), commits=len(data["commits"]))
    if not final.exists():
        staged = state / "staging" / ("seed-" + ident)
        if staged.exists():
            shutil.rmtree(staged)
        shutil.copytree(source, staged)
        if repo == "apache/shenyu":
            shutil.copytree(source.parent/"licenses", staged/"licenses")
        (staged/"snapshot.json").write_text(json.dumps(meta))
        staged.rename(final)
    with db() as conn:
        conn.execute("""INSERT OR IGNORE INTO works(id,repo,ref,effects,status,message,created,head,people,commits)
            VALUES(?,?,?,?,'ready','已保存',?,?,?,?)""",
            (ident,repo,meta["ref"],json.dumps(effects),int(time.time()),head,meta["people"],meta["commits"]))
    return ident, data


def seed(state, db):
    root = Path(__file__).resolve().parents[1]
    import_site(state, db, root/"dist", "apache/shenyu", ["avatar"])
    source = root/"examples"/"hertzbeat"
    ident, data = import_site(state, db, source, "apache/hertzbeat", ["avatar","ecg","constellation"])
    counts, pairs, months = collections.Counter(), collections.Counter(), collections.Counter()
    for stamp, sha, *ids in data["commits"]:
        counts.update(ids)
        pairs.update(itertools.combinations(sorted(set(ids)),2))
        months[datetime.datetime.fromtimestamp(stamp,datetime.timezone.utc).strftime("%Y-%m")] += 1
    ranked = [i for i,_ in counts.most_common(52)]
    index = {p:i for i,p in enumerate(ranked)}
    project = json.loads((source/"project.js").read_text().split("=",1)[1].strip().removesuffix(";"))
    preview = {"id":ident, "nodes":[[data["p"][i][0],counts[i],data["p"][i][1]] for i in ranked],
               "edges":[[index[a],index[b],n] for (a,b),n in pairs.most_common() if a in index and b in index][:95],
               "months":sorted(months.items()),"mark":project["outlineLogo"]}
    tmp = state/"preview.tmp"
    tmp.write_text(json.dumps(preview, ensure_ascii=False, separators=(",",":")))
    tmp.replace(state/"preview-data.json")
