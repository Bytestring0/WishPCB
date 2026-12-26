import json
import subprocess
from pathlib import Path
from contextlib import contextmanager
from .intent import require


def cli(*args):
    proc = subprocess.run(["lceda-pro", *args], capture_output=True, encoding="utf8", timeout=145)
    try:
        response = json.loads(proc.stdout)
    except ValueError as err:
        raise RuntimeError((proc.stderr or proc.stdout)[:500]) from err
    if proc.returncode or response.get("ok") is not True:
        raise RuntimeError(str(response.get("error", response))[:1600])
    return response["value"]


@contextmanager
def session(index):
    result = cli("open", "--path", index.resolve().as_posix(), "--mode", "half_offline", "--headless")
    sid = result["sessionId"]
    try:
        yield sid
    finally:
        status = cli("session", "close", "--session", sid, "--destroy")
        require(status["status"] == "closed", f"未关闭会话 {sid}")


def run_editor(index, action, spec):
    with session(index) as sid:
        if action == "build":
            import time
            for _ in range(120):
                if any(index.parent.glob("panel/*.epan2")):
                    break
                time.sleep(0.25)
        return cli("invoke", "--session", sid, "--timeout", "110000", "--code-file",
                   Path(__file__).with_name("editor.js").resolve().as_posix(),
                   "--args", json.dumps(dict(action=action, spec=spec)))


def check_format(root):
    results = {}
    for ext in ("esch2", "epcb2"):
        file, = root.rglob("*." + ext)
        result = cli("format", "validate", "--file", file.resolve().as_posix(), "--max-problems", "5")
        require(result["ok"] is True, f"格式检查失败 {file.name}")
        results[file.name] = {"records": result["input"]["records"], "summary": result.get("summary")}
    return results


def complete_view_defaults(root):
    """4.1.140 omits these UI defaults on save. Never touch rule or copper records."""
    file, = root.rglob("*.epcb2")
    rows = file.read_text(encoding="utf8").splitlines(keepends=True)
    added = []
    for i, row in enumerate(rows):
        if not row.strip():
            continue
        meta, raw = row.split("||", 1)
        head = json.loads(meta)
        if head["type"] == "PREFERENCE":
            key, default = "preferenceConfig", ""
        elif head["type"] == "PRIMITIVE" and head.get("id") in {
                '["PRIMITIVE","DRC",0]', '["PRIMITIVE","PROHIBITEDREGION",0]', '["PRIMITIVE","PARTITION",0]'}:
            key, default = "display", True
        else:
            continue
        value = json.loads(raw.rstrip().removesuffix("|"))
        if key not in value:
            value[key] = default
            rows[i] = meta + "||" + json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "|\n"
            added.append([head["id"],key,default])
    if added:
        file.write_text("".join(rows), encoding="utf8", newline="\n")
    return added
