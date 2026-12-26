"""Durable width-edit workflow. Project writes are confined to fresh copies."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from subprocess import SubprocessError
from uuid import uuid4

from . import eda, model
from .ir import Snapshot, ensure, length_nm
from .journal import Journal, TERMINAL, exclusive, read, write_json
from .review import WidthPlan
from .verify import audit_width, check_rules, hashes


def fingerprint(index):
    if index.suffix == ".json":
        return {index.name: sha256(index.read_bytes()).hexdigest()}
    ensure(index.suffix == ".eprj3" and index.is_file(), "需要本地 .eprj3 索引或回读 JSON")
    folder = index.parent
    ensure(list(folder.glob("*.eprj3")) == [index], "仅支持独立目录中的单工程")
    ensure(not any(p.is_symlink() or p.is_junction() for p in folder.rglob("*")),
           "工程内不能含外部链接")
    return hashes(folder)


def inspect(index, destination):
    before = fingerprint(index)
    pcb, = read(index)["profile"]["pcbs"]
    formats = eda.check_format(index.parent)
    result = eda.run_editor(index, "verify", {"pcbUuid": pcb})
    result.update(format=formats, hashes=before, version=eda.cli("doctor")["bridgeVersion"])
    write_json(destination, result)
    ensure(before == fingerprint(index), "复验时文件发生变化")
    check_rules(result)
    return result


def clone(index, folder, expected):
    target = folder / index.parent.name
    ensure(not folder.exists() and not folder.is_symlink(), "候选目录已存在")
    folder.mkdir()
    shutil.copytree(index.parent, target)
    out = target / index.name
    ensure(expected == fingerprint(out) == fingerprint(index), "复制时基线发生变化")
    return out


def specify(job, fields, wish):
    ensure(not (fields and wish is not None), "自然语言与显式字段不能同时提交")
    details = {}
    if wish is not None:
        ensure(wish.strip(), "愿望不能为空")
        try:
            fields, provider = model.extract_width(wish)
        except KeyError as exc:
            if exc.args[0] in ("WISH_MODEL", "WISH_BASE_URL", "WISH_API_KEY"):
                job.move("waiting_input", question="未配置模型。可设置环境变量后重提愿望，或直接指定目标和宽度")
                return
            raise ValueError("模型响应结构异常") from None
        except (OSError, RuntimeError, IndexError, TypeError):
            raise ValueError("模型请求失败，请检查连接和配置") from None
        details = {"provider": provider, "wish": wish}
        if "blocked" in fields:
            job.move("unsupported", error=fields["blocked"], **details)
            return
    proposal = dict(job.data.get("proposal", {}))
    if "net" in fields or "segment" in fields:
        proposal.pop("net", None)
        proposal.pop("segment", None)
    proposal.update(fields)
    ensure(set(proposal) <= {"net", "segment", "width"} and
           not ("net" in proposal and "segment" in proposal), "线宽提案字段无效")
    missing = []
    if "net" not in proposal and "segment" not in proposal:
        missing.append("用 --net 指定整网或 --segment 指定一个图元 ID")
    if "width" not in proposal:
        missing.append("用 --width 补充带单位的目标线宽")
    else:
        length_nm(proposal["width"])
    job.move("waiting_input" if missing else "specified", proposal=proposal,
             question="，".join(missing) or None, **details)


def create_plan(job, index):
    if job.data["mode"] == "project":
        stage = clone(index, job.root / ("read-" + uuid4().hex), job.data["baseline"])
        report = inspect(stage, job.root / "baseline.json")
    else:
        report = read(index)
        write_json(job.root / "baseline.json", report)
    base = Snapshot.from_report(report)
    plan = WidthPlan.propose(base, **job.data["proposal"])
    if fingerprint(index) != job.data["baseline"]:
        job.move("conflict", error="读取期间基线发生变化")
        return
    if job.data["mode"] == "project":
        ensure(not plan.unknown_locks, "无法确认目标锁定状态")
        ensure(all(width < plan.width_nm for _, width in plan.before_nm), "当前实写只允许加宽")
    preview = plan.preview()
    preview["mode"] = job.data["mode"]
    job.move("planned", plan=preview)


def candidate_index(root, source):
    return root / "candidate" / source.parent.name / source.name


def check_session_closed(index):
    path = os.path.normcase(str(index.resolve()))
    for session in eda.cli("session", "list"):
        if session.get("status") != "closed" and session.get("path"):
            if os.path.normcase(str(Path(session["path"]).resolve())) == path:
                raise RuntimeError("候选工程仍有活动会话，暂不能复验")


def verify_candidate(job, source, base, plan):
    candidate = candidate_index(job.root, source)
    ensure(fingerprint(candidate) == job.data["staged_files"], "候选文件被外部修改")
    result = inspect(candidate, job.root / "verification.json")
    diff = plan.compare(base, Snapshot.from_report(result))
    check_index(source, candidate)
    patch = audit_width(source.parent, candidate.parent, plan.net, plan.width_nm / 25400,
                        dict(plan.before_nm))
    if fingerprint(source) != job.data["baseline"] or fingerprint(candidate) != job.data["staged_files"]:
        job.move("conflict", error="复验时基线或候选发生变化")
        return
    job.move("verified", result={**diff, **patch, "project": candidate.relative_to(job.root).as_posix(),
                                "manufacturing": "not_evaluated"})


def check_index(source, candidate):
    def normalized(index):
        data = read(index)
        pcb, = data["profile"]["pcbs"].values()
        for key in ("version", "updateTime"):
            pcb.pop(key, None)
        return data
    ensure(normalized(source) == normalized(candidate), "工程配置发生范围外变化")


def advance(job, *, fields=None, wish=None, apply=False, compare=None, recheck=False):
    """Advance to the next user decision. Never replay an interrupted write."""
    ensure(job.state != "new", "任务没有有效记录")
    if job.state in TERMINAL:
        return job.summary()
    source = Path(job.data["source"])
    if job.state == "writing":
        job.move("unknown", error="上次写入中断，须先确认编辑器任务结束，再用 --recheck 只读复验")
        return job.summary()
    decision = apply or compare is not None or recheck
    ensure(sum(map(bool, [apply, compare is not None, recheck])) <= 1, "操作互斥")
    if fields or wish is not None:
        ensure(job.state in ("received", "waiting_input") and not decision, "不能变更已生成的计划")
    if decision:
        ensure(job.state == ("unknown" if recheck else "planned"), "当前状态不允许该操作")
        ensure((job.data["mode"] == "project") == (compare is None), "离线任务只能比对，实机任务只能操作副本")
    if recheck or job.state == "staged":
        try:
            check_session_closed(candidate_index(job.root, source))
        except (RuntimeError, OSError, SubprocessError) as exc:
            raise ValueError("无法确认候选工程会话已关闭，稍后再试") from exc
    try:
        if not source.exists() or fingerprint(source) != job.data["baseline"]:
            job.move("conflict", error="基线已变化，须重新开始")
        elif job.state in ("received", "waiting_input", "specified"):
            if job.state != "specified":
                specify(job, fields or {}, wish)
            if job.state == "specified":
                create_plan(job, source)
        elif decision or job.state == "staged":
            report = read(job.root / "baseline.json")
            base = Snapshot.from_report(report)
            plan = WidthPlan.propose(base, **job.data["proposal"])
            preview = {**plan.preview(), "mode": job.data["mode"]}
            ensure(json.loads(json.dumps(preview)) == job.data["plan"], "基线记录或计划发生变化")
            if compare is not None:
                diff = plan.compare(base, Snapshot.from_report(read(compare)))
                job.move("compared", result={**diff, "scope": "offline_observations_only"})
            if apply:
                candidate = clone(source, job.root / "candidate", job.data["baseline"])
                pcb, = read(candidate)["profile"]["pcbs"]
                job.move("writing")
                eda.run_editor(candidate, "patch_width", {"pcbUuid": pcb, "net": plan.net,
                               "before_nm": plan.before_nm, "width_nm": plan.width_nm})
                job.move("staged", staged_files=fingerprint(candidate))
            if recheck:
                job.move("staged", staged_files=fingerprint(candidate_index(job.root, source)), error=None)
            if job.state == "staged":
                verify_candidate(job, source, base, plan)
    except (OSError, SubprocessError, ValueError, KeyError, TypeError, RuntimeError, IndexError) as exc:
        if job.state == "writing":
            job.move("unknown", error="写入未确认，请在会话结束后用 --recheck 核对，勿重复写入")
        elif job.state == "staged" and isinstance(exc, (OSError, RuntimeError, SubprocessError)):
            raise ValueError("读取候选失败，可 resume 再次复验") from exc
        else:
            job.move("failed", error=str(exc)[:500])
    return job.summary()


def start(root, source, **options):
    source = source.resolve(strict=True)
    root = root.resolve()
    if source.suffix == ".eprj3":
        ensure(not root.is_relative_to(source.parent), "任务目录不能位于工程内部")
    baseline = fingerprint(source)
    root.mkdir(parents=True, exist_ok=False)
    (root / "events").mkdir()
    with exclusive(root):
        job = Journal(root)
        job.move("received", mode="project" if source.suffix == ".eprj3" else "offline",
                 source=str(source), baseline=baseline)
        return advance(job, **options)


def resume(root, **options):
    ensure((root / "events" / "000001.json").is_file(), "任务不存在")
    with exclusive(root):
        return advance(Journal(root), **options)
