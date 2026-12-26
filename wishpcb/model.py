"""Model proposals are untrusted until validated."""
import json
import re

from . import providers
from .intent import validate, require

PROMPT = """你是电路需求解析器。只返回一个 JSON 对象。当前版本只支持独立的等阻分压测试板和单网络加宽。
新板格式 {"op":"build","module":"divider","shape":{"kind":"reuleaux","width_mm":100},"assembly":"hand"}
板框也可为 {"kind":"rectangle","width_mm":72,"height_mm":46}，所有尺寸单位 mm，范围 25 到 200。
hand 表示手焊 0805 10k，basic 表示贴片电阻基础库 0603 1k，均使用三针直插排针。
改版格式 {"op":"widen","net":"MID","width_mil":16}，只支持 SENSE_IN、MID、REF_LOW，6 到 24 mil。
严格遵守用户指定的尺寸、工艺和功能。缺少必要信息或任一要求无法实现则只返回 {"blocked":"具体原因或问题"}。
禁止代码、额外字段或自行替换需求。"""


def _chat(wish, prompt):
    schema = None
    if prompt.startswith(WIDTH_PROMPT):
        schema = {"type": "object", "properties": {
            k: {"type": "string"} for k in ("net", "segment", "width", "blocked")},
            "additionalProperties": False}
    return providers.chat(wish, prompt, schema)


def propose(wish):
    text, source = _chat(wish, PROMPT)
    plan = json.loads(text)
    if isinstance(plan, dict) and "blocked" in plan:
        raise ValueError(plan["blocked"])
    return validate(plan), source


WIDTH_PROMPT = """Extract a single PCB trace width change from Chinese. Return JSON only. Copy the exact target identifier and exact width with unit from the user. For a whole net (整网/所有走线), use net. For one trace with an ID, use segment. Omit any missing field. Never invent values. For unsupported edits return {"blocked":"unsupported"}.
Examples:
把 VBUS 整网线宽改到 20mil => {"net":"VBUS","width":"20mil"}
将图元 ID ab12 这一段改到 0.25mm => {"segment":"ab12","width":"0.25mm"}
把 SDA 整网加宽 => {"net":"SDA"}
换芯片 => {"blocked":"unsupported"}
"""


def extract_width(wish):
    """Only the wish is sent. One schema repair is allowed, never an EDA retry."""
    from .ir import length_nm
    for attempt in range(2):
        prompt = WIDTH_PROMPT + ("\n上次格式有误，严格按上述字段输出单个 JSON 对象。" if attempt else "")
        text, provider = _chat(wish, prompt)
        try:
            fields = json.loads(text)
            require(type(fields) is dict and all(type(v) is str and v.strip() for v in fields.values()),
                    "模型输出必须为字符串字段")
            if set(fields) != {"blocked"}:
                require(set(fields) <= {"segment", "net", "width"} and not ("segment" in fields and "net" in fields),
                        "模型输出包含非法操作")
                if "width" in fields:
                    values = re.findall(r"(?<![0-9.+-])[0-9]+(?:\.[0-9]+)?\s*(?:mm|mil|nm)(?![A-Za-z])", wish)
                    require(length_nm(fields["width"]) in [length_nm(v) for v in values],
                            "目标线宽必须来自明确量值")
                for key in ("segment", "net"):
                    if key in fields:
                        literal = re.escape(fields[key])
                        require(re.search(rf"(?<![A-Za-z0-9_]){literal}(?![A-Za-z0-9_])", wish),
                                "目标不在原话中")
                if "net" in fields:
                    require(re.search(r"整网|全网|整个网络|所有走线|全部走线|整条网络|whole net|entire net",
                                      wish, re.I), "未明确授权整网修改")
            return fields, {**provider, "attempts": attempt + 1}
        except (TypeError, ValueError):
            if attempt:
                raise ValueError("模型两次未返回合规的线宽建议") from None
