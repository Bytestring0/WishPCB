"""Run a controlled failure on a fresh copy, never the supplied project."""
from pathlib import Path
import argparse
import json
import shutil

from .eda import cli, session
from .intent import require
from .verify import hashes


def probe(base, dest):
    require(not dest.resolve().is_relative_to(base.resolve()), "输出目录须独立")
    source = base / "board"
    expected = json.loads((base / "result.json").read_text(encoding="utf8"))["hashes"]
    require(hashes(source) == expected, "基线已变化")
    dest.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source, dest / "board")
    with session(dest / "board" / "board.eprj3") as sid:
        report = cli("invoke", "--session", sid, "--timeout", "110000", "--code-file",
                     Path(__file__).with_name("fault.js").resolve().as_posix())
    (dest / "failure.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    for phase in ("before", "restored"):
        r = report[phase]
        require(r["state"] == "passed" and r["failedItems"] == r["totalCount"] == 0
                and r["violations"] == [], "基线或回退结果异常")
    r = report["fault"]
    require(r["state"] == "failed" and r["failedItems"] == 0 and r["totalCount"] > 0 and
            any(report["id"] in (v["obj1"],v["obj2"]) for v in r["violations"]), "未检出注入的故障")
    require(hashes(source) == expected, "基线发生变化")
    print("故障注入检出并撤销", r["totalCount"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("base", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    probe(args.base, args.dest)
