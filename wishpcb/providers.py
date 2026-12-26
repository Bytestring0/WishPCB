"""HTTP adapters for structured proposals. No access to projects or editor APIs."""
import json
import os
import re
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .intent import require

# The endpoint includes the API version where applicable.
ROUTES = {
    "compatible": ("chat", None),
    "openai": ("chat", "https://api.openai.com/v1"),
    "anthropic": ("messages", "https://api.anthropic.com/v1"),
    "gemini": ("generateContent", "https://generativelanguage.googleapis.com/v1beta"),
    "deepseek": ("chat", "https://api.deepseek.com"),
    "qwen": ("chat", None),
    "openrouter": ("chat", "https://openrouter.ai/api/v1"),
    "ollama": ("ollama", "http://127.0.0.1:11434"),
    "lmstudio": ("chat", "http://127.0.0.1:1234/v1"),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_for(wish, prompt, schema=None):
    name = os.getenv("WISH_PROVIDER", "compatible").strip().lower()
    require(name in ROUTES, "未知 WISH_PROVIDER，运行 providers 查看可用名称")
    protocol, endpoint = ROUTES[name]
    model = os.environ["WISH_MODEL"].strip()
    require(model, "WISH_MODEL 不能为空")
    base = endpoint or os.environ["WISH_BASE_URL"].rstrip("/")
    url = urlsplit(base)
    require(url.hostname and url.username is None and not url.query and not url.fragment
            and not any(c.isspace() or c == "\\" for c in base), "模型地址无效")
    require(url.scheme == "https" or (url.scheme == "http" and url.hostname in
            ("localhost", "127.0.0.1", "::1")), "远端模型须使用 HTTPS")
    if name == "qwen":
        require(url.hostname.endswith((".aliyuncs.com", ".aliyun.com")), "请使用百炼控制台提供的地址")
    headers = {"Content-Type": "application/json"}
    key = None if name in {"lmstudio", "ollama"} else os.getenv("WISH_API_KEY")
    if name not in {"lmstudio", "ollama", "compatible"} and not key:
        raise KeyError("WISH_API_KEY")
    user = {"role": "user", "content": wish}
    if protocol == "messages":
        path = "/messages"
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        body = {"model": model, "system": prompt, "messages": [user], "max_tokens": 2048}
    elif protocol == "generateContent":
        require(re.fullmatch(r"[A-Za-z0-9_.-]+", model), "请填写 Gemini 模型短名")
        path = f"/models/{model}:generateContent"
        headers["x-goog-api-key"] = key
        body = {"systemInstruction": {"parts": [{"text": prompt}]},
                "contents": [{"role": "user", "parts": [{"text": wish}]}],
                "generationConfig": {"responseMimeType": "application/json"}}
    else:
        path = "/api/chat" if protocol == "ollama" else "/chat/completions"
        if key:
            headers["Authorization"] = "Bearer " + key
        body = {"model": model, "messages": [{"role": "system", "content": prompt}, user]}
        if protocol == "ollama":
            body.update(stream=False, format=schema or "json")
        if name == "lmstudio":
            body.update(temperature=0, max_tokens=1024)
            if schema:
                body["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": "width", "strict": True, "schema": schema}}
    return Request(base + path, json.dumps(body).encode(), headers), {
        "provider": name, "protocol": protocol, "host": url.hostname, "model": model}


def parse(data, protocol):
    if protocol == "messages":
        require(data.get("stop_reason") in (None, "end_turn", "stop_sequence"), "模型未正常结束")
        text = "".join(p["text"] for p in data["content"] if p["type"] == "text")
    elif protocol == "generateContent":
        candidate = data["candidates"][0]
        require(candidate.get("finishReason") in (None, "STOP"), "模型未正常结束")
        text = "".join(p["text"] for p in candidate["content"]["parts"] if not p.get("thought"))
    elif protocol == "ollama":
        require(data["done"] and data.get("done_reason") != "length", "模型未正常结束")
        text = data["message"]["content"]
    else:
        choice = data["choices"][0]
        require(choice.get("finish_reason") in (None, "stop"), "模型未正常结束")
        text = choice["message"]["content"]
    require(isinstance(text, str) and text.strip(), "模型未返回文本")
    return text


def chat(wish, prompt, schema=None):
    req, info = request_for(wish, prompt, schema)
    started = monotonic()
    try:
        with build_opener(NoRedirect).open(req, timeout=60) as response:
            data = json.loads(response.read(2_000_001))
        result = parse(data, info["protocol"])
        returned = data.get("model") or data.get("modelVersion")
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        status = getattr(exc, "code", None)
        reason = f"HTTP {status}" if status else "请检查连接、模型及响应格式"
        raise ValueError(f"模型请求未完成，{reason}") from None
    return result, {**info, "returned": returned, "elapsed_ms": round(1000 * (monotonic()-started))}
