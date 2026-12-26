"""Finite hardware vocabulary. Never evaluate model-supplied source."""
from math import isfinite, sqrt

PARTS = {
    "hand": {"code": "C17414", "package": "0805", "value": "10kΩ"},
    "basic": {"code": "C21190", "package": "0603", "value": "1kΩ"},
}
HEADER = "C2937625"
NETS = {"H1": {"1": "SENSE_IN", "2": "MID", "3": "REF_LOW"},
        "R1": {"1": "MID", "2": "SENSE_IN"},
        "R2": {"1": "REF_LOW", "2": "MID"}}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def bounded(n, lo, hi):
    require(type(n) in (float, int) and isfinite(n) and lo <= n <= hi,
            f"数值应在 {lo} 到 {hi} 之间")
    return n


def validate(plan):
    require(type(plan) is dict, "期望单个 JSON 对象")
    if plan.get("op") == "widen":
        require(set(plan) == {"op", "net", "width_mil"} and plan["net"] in NETS["H1"].values(),
                "改版仅能选择一个已知网络和目标线宽")
        bounded(plan["width_mil"], 6, 24)
    else:
        require(set(plan) == {"op", "module", "shape", "assembly"} and plan["op"] == "build",
                "未知操作或字段")
        require(plan["module"] == "divider" and plan["assembly"] in PARTS, "不支持此模块或工艺")
        shape = plan["shape"]
        require(type(shape) is dict, "缺少板框对象")
        if shape.get("kind") == "reuleaux":
            require(set(shape) == {"kind", "width_mm"}, "莱洛三角形只接受定宽")
        else:
            require(shape.get("kind") == "rectangle" and set(shape) == {"kind", "width_mm", "height_mm"},
                    "需要矩形长宽")
            bounded(shape["height_mm"], 25, 200)
        bounded(shape["width_mm"], 25, 200)
    return plan


def outline(shape):
    w = shape["width_mm"] / 0.0254
    if shape["kind"] == "rectangle":
        h = shape["height_mm"] / 0.0254
        return ["R", -w/2, h/2, w, h, 0, 0]
    # Clockwise vertices in board coordinates. Each arc spans 60 degrees.
    y = w / sqrt(3)
    return [0, y, "ARC", -60, w/2, -y/2, "ARC", -60, -w/2, -y/2, "ARC", -60, 0, y]


def compile_plan(plan):
    validate(plan)
    if plan["op"] == "widen":
        return plan.copy()
    return {**plan, "part": PARTS[plan["assembly"]], "header": HEADER,
            "nets": NETS, "outline": outline(plan["shape"])}
