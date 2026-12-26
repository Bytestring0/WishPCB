"""Immutable, board-independent projection of EDA connectivity and straight traces."""
from dataclasses import asdict, dataclass
from decimal import Decimal
from hashlib import sha256
import json
import re


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def length_nm(text):
    """Parse an exact positive length. Do not silently round user input."""
    match = re.fullmatch(r"([0-9]{1,9})(?:\.([0-9]{1,12}))?\s*(mm|mil|nm)", text.strip())
    ensure(match, "长度需为正数并带 mm、mil 或 nm 单位")
    whole, fraction, unit = match.groups()
    fraction = fraction or ""
    numerator = int(whole + fraction) * {"mm": 1000000, "mil": 25400, "nm": 1}[unit]
    nm, rem = divmod(numerator, 10 ** len(fraction))
    ensure(nm > 0 and not rem, "长度必须可精确转换为正整数纳米")
    return nm


def _name(value):
    ensure(isinstance(value, str) and value.strip(), "缺少有效对象标识")
    return value


def _mil(value):
    ensure(type(value) in (int, float), "坐标或线宽不是数字")
    d = Decimal(str(value))
    ensure(d.is_finite() and abs(d) < 10**9, "无效的编辑器数值")
    return int((d * 25400).to_integral_value())


def _point(xy):
    ensure(isinstance(xy, list) and len(xy) == 2, "需要二维坐标")
    return _mil(xy[0]), _mil(xy[1])


@dataclass(frozen=True, order=True)
class Track:
    id: str
    net: str
    layer: int
    start_nm: tuple[int, int]
    end_nm: tuple[int, int]
    width_nm: int
    locked: bool | None


@dataclass(frozen=True, order=True)
class Terminal:
    ref: str
    pin: str
    net: str
    pad_nm: tuple[int, int]


@dataclass(frozen=True)
class Snapshot:
    terminals: tuple[Terminal, ...]
    tracks: tuple[Track, ...]
    outline_json: str
    files: tuple[tuple[str, str], ...]

    @property
    def revision(self):
        encoded = json.dumps(asdict(self), sort_keys=True, separators=(",", ":")).encode()
        return sha256(encoded).hexdigest()

    @classmethod
    def from_report(cls, report):
        """Read saved single-board reports. Missing lock information stays unknown."""
        ensure(isinstance(report, dict), "需要 EDA 回读对象")
        sch, pcb, pads = report["sch"], report["pcb"], report["pads"]
        ensure(isinstance(sch, dict) and sch and sch == pcb, "原理图和 PCB 网络不一致")
        ensure(isinstance(pads, dict), "缺少焊盘数据")
        terms, seen = [], set()
        for ref, pins in sch.items():
            ensure(isinstance(pins, dict) and pins, "器件引脚为空")
            for pin, net in pins.items():
                key = _name(ref) + "." + _name(pin)
                ensure(key not in seen, "焊盘映射存在歧义")
                seen.add(key)
                pad = pads.get(key)
                ensure(isinstance(pad, list) and len(pad) == 3 and pad[2] == net,
                       f"焊盘与逻辑网络不一致 {key}")
                terms.append(Terminal(ref, pin, _name(net), _point(pad[:2])))
        ensure(set(pads) == seen, "存在无对应逻辑引脚的焊盘")
        nets = {t.net for t in terms}
        tracks = {}
        ensure(isinstance(report["lines"], list), "缺少走线列表")
        for line in report["lines"]:
            ensure(isinstance(line, dict), "无效的走线记录")
            uid, net, layer = _name(line["id"]), _name(line["net"]), line["layer"]
            ensure(uid not in tracks and net in nets, f"走线 ID 重复或网络未知 {uid}")
            lock = line.get("locked")
            ensure(lock is None or type(lock) is bool, "无效的锁定状态")
            ensure(type(layer) is int and layer > 0, "无效图层")
            a, b = _point(line["from"]), _point(line["to"])
            width = _mil(line["width"])
            ensure(a != b and width > 0, "走线长度或线宽无效")
            tracks[uid] = Track(uid, net, layer, a, b, width, lock)
        outlines = report["outlines"]
        ensure(isinstance(outlines, list) and outlines and all(
            isinstance(path, list) and path for path in outlines), "缺少板框")
        files = report["hashes"]
        ensure(isinstance(files, dict) and files and all(
            isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in files.values()),
            "缺少有效的文件摘要")
        return cls(tuple(sorted(terms)), tuple(sorted(tracks.values())),
                   json.dumps(outlines, allow_nan=False), tuple(sorted(files.items())))
