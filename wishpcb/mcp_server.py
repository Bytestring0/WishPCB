"""Optional stdio interface. Only the launcher selects files and directories."""
import argparse
from pathlib import Path
from uuid import uuid4
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import jobs
from .ir import Snapshot, ensure
from .journal import Journal, read


def serve(source, root, candidate=None):
    source = source.resolve(strict=True)
    root = root.resolve()
    project = source.suffix == ".eprj3"
    ensure(not project or not root.is_relative_to(source.parent), "任务目录不能位于工程内部")
    baseline = jobs.fingerprint(source)
    if candidate is not None:
        candidate = candidate.resolve(strict=True)
        ensure(not project and candidate.suffix == ".json", "候选回读仅用于离线比对")
        expected = jobs.fingerprint(candidate)
    server = FastMCP("WishPCB", log_level="ERROR")
    active = set()
    snapshot = None

    def lookup(job_id):
        if job_id not in active:
            raise ValueError("本次会话没有该任务")
        path = root / job_id
        ensure(path.resolve() == path, "任务目录已变化")
        job = Journal(path)
        ensure(job.data.get("source") == str(source) and job.data.get("baseline") == baseline,
               "任务与绑定基线不符")
        return job

    def check_source():
        ensure(jobs.fingerprint(source) == baseline, "基线已变化，请重新启动服务")

    def summary(uid, data):
        result = {"job_id": uid, **data}
        if result.get("error"):
            result["error"] = "请在本机查看任务日志"
        return result

    @server.tool()
    def list_targets(offset: int = 0) -> dict[str, Any]:
        """列出绑定基线上的直线段，每页最多 100 段。实机模式首次查询会打开工程副本。"""
        nonlocal snapshot
        check_source()
        ensure(offset >= 0, "无效偏移")
        if snapshot is None:
            if project:
                root.mkdir(parents=True, exist_ok=True)
                folder = root / ("inspect-" + uuid4().hex)
                copy = jobs.clone(source, folder, baseline)
                report = jobs.inspect(copy, folder / "baseline.json")
            else:
                report = read(source)
            check_source()
            snapshot = Snapshot.from_report(report)
        return {"revision": snapshot.revision, "total": len(snapshot.tracks),
                "tracks": [{"segment": t.id, "net": t.net, "width_nm": t.width_nm, "locked": t.locked}
                           for t in snapshot.tracks[offset:offset+100]]}

    def propose(uid, segment, net, width, *, new):
        check_source()
        ensure(segment is None or net is None, "只能选择一个图元或一个网络")
        fields = {k: v for k, v in dict(segment=segment, net=net, width=width).items() if v is not None}
        ensure(all(0 < len(v.strip()) <= 256 for v in fields.values()), "字段为空或太长")
        if new:
            data = jobs.start(root / uid, source, fields=fields)
            active.add(uid)
        else:
            job = lookup(uid)
            ensure(job.state == "waiting_input" and fields, "仅允许补充待询问的任务")
            data = jobs.resume(job.root, fields=fields)
        lookup(uid)
        return summary(uid, data)

    @server.tool()
    def plan_width(segment: str | None = None, net: str | None = None, width: str | None = None) -> dict[str, Any]:
        """仅预览。明确整网才填 net，单段用 segment，线宽须带单位。缺失字段留空并向用户追问。"""
        return propose(uuid4().hex, segment, net, width, new=True)

    @server.tool()
    def complete_width(job_id: str, segment: str | None = None, net: str | None = None,
                       width: str | None = None) -> dict[str, Any]:
        """用用户补充的字段继续 waiting_input 任务，不能写入工程。"""
        return propose(job_id, segment, net, width, new=False)

    @server.tool()
    def job_status(job_id: str) -> dict[str, Any]:
        """返回本次会话任务的状态和差分预览。"""
        return summary(job_id, lookup(job_id).summary())

    if candidate is not None:
        @server.tool()
        def compare_width(job_id: str) -> dict[str, Any]:
            """与启动时绑定的候选回读做离线比对，不运行 ERC/DRC。"""
            job = lookup(job_id)
            ensure(job.state == "planned", "需要已预览的离线任务")
            ensure(jobs.fingerprint(candidate) == expected, "候选回读已变化")
            return summary(job_id, jobs.resume(job.root, compare=candidate))

    server.run(transport="stdio")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--jobs", type=Path, required=True)
    parser.add_argument("--candidate", type=Path)
    args = parser.parse_args()
    serve(args.source, args.jobs, args.candidate)


if __name__ == "__main__":
    main()
