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
    jobs = sub.add_parser("job", help="保存、补充或恢复线宽改版任务")
    actions = jobs.add_subparsers(dest="action", required=True)
    for action in ("start", "resume", "status"):
        task = actions.add_parser(action)
        task.add_argument("directory", type=Path)
        if action == "status":
            continue
        if action == "start":
            task.add_argument("source", type=Path, help=".eprj3 工程索引或离线回读 JSON")
        target = task.add_mutually_exclusive_group()
        target.add_argument("--segment")
        target.add_argument("--net")
        task.add_argument("--width")
        task.add_argument("--wish", help="将此文本发给已配置的模型")
        if action == "resume":
            decision = task.add_mutually_exclusive_group()
            decision.add_argument("--compare", type=Path, help="离线比对候选记录")
            decision.add_argument("--apply", action="store_true", help="仅在项目副本上执行预览计划")
            decision.add_argument("--recheck", action="store_true", help="中断写入后只读核对副本")
    sub.add_parser("providers", help="显示支持的模型协议和默认服务地址")
    sub.add_parser("doctor")
    args = parser.parse_args()
    if args.command == "providers":
        from .providers import ROUTES
        for name, (protocol, url) in ROUTES.items():
            print(name, protocol, url or "WISH_BASE_URL")
    elif args.command == "doctor":
        print(eda.cli("doctor"))
    elif args.command == "job":
        from . import jobs
        try:
            if args.action == "status":
                job = jobs.Journal(args.directory)
                if job.state == "new":
                    parser.error("任务不存在")
                result = job.summary()
            else:
                fields = {k: vars(args)[k] for k in ("net", "width", "segment") if vars(args)[k] is not None}
                if args.action == "start":
                    result = jobs.start(args.directory, args.source, fields=fields, wish=args.wish)
                else:
                    result = jobs.resume(args.directory, fields=fields, wish=args.wish,
                                         compare=args.compare, apply=args.apply, recheck=args.recheck)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if result["state"] in {"unknown", "failed", "conflict", "unsupported"}:
            raise SystemExit(2)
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
        try:
            plan, source = model.propose(args.wish)
        except (KeyError, ValueError, TypeError) as exc:
            parser.error(f"无法生成计划，{exc}")
        write(args.output, plan)
        print(source, plan)
    else:
        run(read(args.plan), args.output, args.base)


if __name__ == "__main__":
    main()
