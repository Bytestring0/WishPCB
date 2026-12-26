"""python -m wishpcb ..."""
import argparse
import json
import shutil
from pathlib import Path
from datetime import datetime, timezone

from . import eda, model
from .intent import compile_plan, require
from .verify import hashes, check_report, check_patch


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, value):
    with path.open("x", encoding="utf8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def verify(root, shape):
    board = root / "board"
    formats = eda.check_format(board)
    snapshot = hashes(board)
    report = eda.run_editor(board / "board.eprj3", "verify", {})
    report["format"] = formats
    report["hashes"] = snapshot
    report["time"] = datetime.now(timezone.utc).isoformat()
    report["version"] = eda.cli("doctor")["bridgeVersion"]
    write(root / "verification.json", report)
    require(snapshot == hashes(board), "复验时文件发生变化")
    check_report(report, shape)
    return report


def run(plan, root, base=None):
    spec = compile_plan(plan)
    require((base is not None) == (plan["op"] == "widen"), "仅增量改版需要 --base")
    if base:
        require(not root.resolve().is_relative_to(base.resolve()), "不能把结果写入基线目录")
        source = base / "board"
        old = read(base / "result.json")
        require(old["hashes"] == hashes(source), "基线已被修改，拒绝套用旧计划")
        shape = old["shape"]
    else:
        shape = spec["shape"]
    root.mkdir(parents=True, exist_ok=False)
    write(root / "plan.json", plan)
    board = root / "board"
    index = board / "board.eprj3"
    if base:
        shutil.copytree(source, board)
    else:
        board.mkdir()
        index.write_text("{}\n", encoding="utf8")
    changed = eda.run_editor(index, spec["op"], spec)
    write(root / "editor.json", changed)
    fixes = eda.complete_view_defaults(board)
    write(root / "view-defaults.json", fixes)
    report = verify(root, shape)
    result = {"shape": shape, "hashes": report["hashes"], "scope": "divider-only",
              "release": "not-evaluated", "bom": old["bom"] if base else changed["bom"]}
    if base:
        require(old["hashes"] == hashes(source), "原工程发生变化")
        result["base_hashes"] = old["hashes"]
        result["patch"] = check_patch(source, board, plan, changed["changed"])
        require(all(t["width"] == plan["width_mil"] for t in report["lines"]
                    if t["net"] == plan["net"]), "线宽回读不符")
    write(root / "result.json", result)
    print("分压测试通过，制造未评估", index.resolve())


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    ask = sub.add_parser("ask")
    ask.add_argument("wish")
    ask.add_argument("output", type=Path)
    build = sub.add_parser("run")
    build.add_argument("plan", type=Path)
    build.add_argument("output", type=Path)
    build.add_argument("--base", type=Path)
    review = sub.add_parser("review", help="离线预览线宽改版，可与另一份 EDA 回读记录比对")
    review.add_argument("baseline", type=Path)
    target = review.add_mutually_exclusive_group(required=True)
    target.add_argument("--segment")
    target.add_argument("--net")
    review.add_argument("--width", required=True)
    review.add_argument("--compare", type=Path)
    sub.add_parser("doctor")
    args = parser.parse_args()
    if args.command == "doctor":
        print(eda.cli("doctor"))
    elif args.command == "review":
        from .ir import Snapshot
        from .review import WidthPlan
        try:
            base = Snapshot.from_report(read(args.baseline))
            plan = WidthPlan.propose(base, args.width, net=args.net, segment=args.segment)
            result = plan.preview()
            if args.compare:
                result.update(plan.compare(base, Snapshot.from_report(read(args.compare))))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            parser.error(f"离线审阅未通过，{exc}")
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif args.command == "ask":
        plan, source = model.propose(args.wish)
        write(args.output, plan)
        print(source, plan)
    else:
        run(read(args.plan), args.output, args.base)


if __name__ == "__main__":
    main()
