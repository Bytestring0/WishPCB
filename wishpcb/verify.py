import hashlib
import json
from math import isclose
from .intent import NETS, require, outline


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def check_report(report, shape):
    require(report["sch"] == report["pcb"] == NETS, "网表与预期不一致")
    require({k: v[2] for k, v in report["pads"].items()} ==
            {ref+"."+pin: net for ref, pins in NETS.items() for pin, net in pins.items()},
            "焊盘网络不匹配")
    require(report["erc"] == [], "原理图检查有告警或错误")
    drc = report["drc"]
    require(drc["state"] == "passed" and drc["totalCount"] == drc["failedItems"] == 0
            and drc["violations"] == [], "PCB 检查失败或不完整")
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
    before, after = atoms(original), atoms(copy)
    wanted = {k for k, v in before.items() if k[1] == "LINE" and v.get("netName") == spec["net"]}
    require(wanted and {k[2] for k in wanted} == set(ids), "变更对象与预期不符")
    for k in wanted:
        require(before[k]["width"] < spec["width_mil"], "目标线宽未增加")
        before[k]["width"] = spec["width_mil"]
    # The editor regenerates teardrop paths and IDs around changed segments.
    # Compare attachment identities, layers and metadata instead of volatile IDs.
    def derived(records):
        keys = [k for k, v in records.items() if k[1] == "TEARDROP" and
                v.get("netName") == spec["net"] and set(ids).intersection(v["refs"])]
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


