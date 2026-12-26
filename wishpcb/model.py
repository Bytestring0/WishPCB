"""A host can write JSON directly. This adapter is for chat-completions APIs."""
import json
import os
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


def propose(wish):
    base = os.environ["WISH_BASE_URL"].rstrip("/")
    url = urlparse(base)
    require(url.scheme == "https" or (url.scheme == "http" and url.hostname in
            ("localhost", "127.0.0.1", "::1")), "远端模型须使用 HTTPS")
    model = os.environ["WISH_MODEL"]
    headers = {"Content-Type": "application/json"}
    if key := os.getenv("WISH_API_KEY"):
        headers["Authorization"] = "Bearer " + key
    body = {"model": model, "messages": [{"role": "system", "content": PROMPT},
                                          {"role": "user", "content": wish}]}
    req = Request(base + "/chat/completions", json.dumps(body).encode(), headers)
    with urlopen(req, timeout=60) as response:
        data = json.load(response)
    plan = json.loads(data["choices"][0]["message"]["content"])
    if isinstance(plan, dict) and "blocked" in plan:
        raise ValueError(plan["blocked"])
    return validate(plan), {"host": url.hostname, "model": model, "returned": data.get("model")}
