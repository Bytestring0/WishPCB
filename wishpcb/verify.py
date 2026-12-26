import hashlib
import json
from math import isclose
from .intent import NETS, require, outline


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def check_rules(report):
    require(report.get("erc") == [], "原理图检查有告警、错误或缺失")
    drc = report.get("drc")
    require(isinstance(drc, dict) and drc.get("state") == "passed" and
            all(type(drc.get(k)) is int and drc[k] == 0 for k in ("totalCount", "failedItems"))
            and drc.get("violations") == [], "PCB 检查失败或不完整")


def check_report(report, shape):
    require(report["sch"] == report["pcb"] == NETS, "网表与预期不一致")
    require({k: v[2] for k, v in report["pads"].items()} ==
            {ref+"."+pin: net for ref, pins in NETS.items() for pin, net in pins.items()},
            "焊盘网络不匹配")
    check_rules(report)
    require(len(report["lines"]) == 9 and len({t["id"] for t in report["lines"]}) == 9,
            "分压模块走线不完整")
    path, = report["outlines"]
    expected = outline(shape)
    require(len(path) == len(expected) and all(
        a == b if isinstance(b, str) else isclose(a, b, abs_tol=0.002)
        for a, b in zip(path, expected)), f"板框回读不符 {path}")


def atoms(root):
    """Compare decoded payloads, ignoring volatile document versions and tickets."""
    pcb, = root.rglob("*.epcb2")
    data = {}
    for row in pcb.read_text(encoding="utf8").splitlines():
        if not row:
            continue
        meta, raw = row.removesuffix("|").split("||", 1)
        head, value = json.loads(meta), json.loads(raw) if raw else None
        if head["type"] == "DOCHEAD":
            doc = value["uuid"]
            continue
        key = (doc, head["type"], head.get("id"))
        require(key not in data, "检测到多版本记录，暂不支持在此工程改版")
        data[key] = value
    return {k: v for k, v in data.items() if v is not None}


def check_patch(original, copy, spec, ids):
    return audit_width(original, copy, spec["net"], spec["width_mil"], ids, whole_net=True)


def audit_width(original, copy, net, width_mil, ids, *, whole_net=False):
    """Check all PCB records independently of the editor's reported write set."""
    before, after = atoms(original), atoms(copy)
    ids = set(ids)
    wanted = {k for k, v in before.items() if k[1] == "LINE" and v.get("netName") == net
              and (whole_net or k[2] in ids)}
    require(wanted and len(wanted) == len(ids) and {k[2] for k in wanted} == ids, "变更对象与预期不符")
    for k in wanted:
        require(not before[k].get("locked") and before[k]["width"] < width_mil, "走线锁定或目标未加宽")
        require(k in after and isclose(after[k]["width"], width_mil, rel_tol=0, abs_tol=0.5/25400),
                "线宽没有按计划落盘")
        before[k]["width"] = after[k]["width"]
    # The editor regenerates teardrop paths and IDs around changed segments.
    # Compare attachment identities, layers and metadata instead of volatile IDs.
    def derived(records):
        keys = [k for k, v in records.items() if k[1] == "TEARDROP" and
                v.get("netName") == net and ids.intersection(v["refs"])]
        signatures = []
        for k in keys:
            v = records.pop(k)
            v.pop("path")
            v["refs"] = sorted(v["refs"])
            signatures.append(json.dumps(v, sort_keys=True))
        return sorted(signatures)

    attached = derived(before)
    require(attached == derived(after), "泪滴连接对象发生变化")
    require(before == after, "检测到范围外 PCB 数据变更")
    require(hashes(original / "sch") == hashes(copy / "sch"), "原理图文件变化")
    return {"linked_teardrops": len(attached), "changed_ids": sorted(ids), "protected_pcb_atoms": len(before)-len(ids),
            "schematic_bytes_unchanged": True}


