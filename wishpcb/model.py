"""A host can write JSON directly. This adapter is for chat-completions APIs."""
import json
import os
import re
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .intent import validate, require

PROMPT = """你是电路需求解析器。只返回一个 JSON 对象。当前版本只支持独立的等阻分压测试板和单网络加宽。
新板格式 {"op":"build","module":"divider","shape":{"kind":"reuleaux","width_mm":100},"assembly":"hand"}
板框也可为 {"kind":"rectangle","width_mm":72,"height_mm":46}，所有尺寸单位 mm，范围 25 到 200。
hand 表示手焊 0805 10k，basic 表示贴片电阻基础库 0603 1k，均使用三针直插排针。
改版格式 {"op":"widen","net":"MID","width_mil":16}，只支持 SENSE_IN、MID、REF_LOW，6 到 24 mil。
严格遵守用户指定的尺寸、工艺和功能。缺少必要信息或任一要求无法实现则只返回 {"blocked":"具体原因或问题"}。
禁止代码、额外字段或自行替换需求。"""


def _chat(wish, prompt):
    base = os.environ["WISH_BASE_URL"].rstrip("/")
    url = urlparse(base)
    require(url.scheme == "https" or (url.scheme == "http" and url.hostname in
            ("localhost", "127.0.0.1", "::1")), "远端模型须使用 HTTPS")
    model = os.environ["WISH_MODEL"]
    headers = {"Content-Type": "application/json"}
    if key := os.getenv("WISH_API_KEY"):
        headers["Authorization"] = "Bearer " + key
    body = {"model": model, "messages": [{"role": "system", "content": prompt},
                                          {"role": "user", "content": wish}]}
    req = Request(base + "/chat/completions", json.dumps(body).encode(), headers)
    with urlopen(req, timeout=60) as response:
        data = json.load(response)
    return data["choices"][0]["message"]["content"], {
        "host": url.hostname, "model": model, "returned": data.get("model")}


def propose(wish):
    text, source = _chat(wish, PROMPT)
    plan = json.loads(text)
    if isinstance(plan, dict) and "blocked" in plan:
        raise ValueError(plan["blocked"])
    return validate(plan), source


WIDTH_PROMPT = """只抽取单一走线线宽调整要求。输出 JSON 对象，禁止脚本、路径和执行参数。
明确整网时可用 {"net":"网络名","width":"0.4mm"}，明确单段且给出图元 ID 时可用
{"segment":"图元ID","width":"16mil"}。只允许原文明确的字段，缺少的省略。
范围不清不能扩展成整网。单位只允许 mm、mil 或 nm。不要取整或换算。
若同时要求其他修改或不属于线宽调整，返回 {"blocked":"原因"}。"""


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
                    require(key not in fields or fields[key] in wish, "目标不在原话中")
            return fields, {**provider, "attempts": attempt + 1}
        except (TypeError, ValueError):
            if attempt:
                raise ValueError("模型两次未返回合规的线宽建议") from None
