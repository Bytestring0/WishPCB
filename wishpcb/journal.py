"""Local jobs. One writer, one immutable file per committed transition."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .ir import ensure


ALLOWED = {
    "new": {"received"},
    "received": {"waiting_input", "specified"},
    "waiting_input": {"specified", "waiting_input"},
    "specified": {"planned"},
    "planned": {"writing", "compared"},
    "writing": {"staged", "unknown"},
    "unknown": {"staged"},
    "staged": {"verified"},
}
TERMINAL = {"verified", "compared", "failed", "conflict", "unsupported"}


def write_json(path, data):
    with NamedTemporaryFile("w", encoding="utf8", dir=path.parent, delete=False) as f:
        json.dump(data, f, allow_nan=False, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


@contextmanager
def exclusive(root):
    # OS releases the lock even if an editor invocation or Python process dies.
    with (root / ".lock").open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("任务正在执行，无法重复启动") from exc
        yield


class Journal:
    def __init__(self, root: Path):
        self.root = root
        self.state = "new"
        self.data = {}
        self.history = []
        for path in sorted((root / "events").glob("*.json")):
            self._record(read(path))

    def _record(self, event):
        ensure(event["seq"] == len(self.history) + 1 and event["from"] == self.state
               and self.permits(event["state"]), "任务日志缺失或顺序错误")
        self.state = event["state"]
        self.history.append(self.state)
        self.data.update(event["details"])

    def permits(self, state):
        return self.state not in TERMINAL and (
            state in ALLOWED[self.state] or state in {"failed", "unsupported", "conflict"})

    def move(self, state, **details):
        ensure(self.permits(state), f"不能从 {self.state} 转入 {state}")
        seq = len(self.history) + 1
        event = {"seq": seq, "from": self.state, "state": state, "details": details,
                 "at": datetime.now(timezone.utc).isoformat()}
        path = self.root / "events" / f"{seq:06}.json"
        ensure(not path.exists(), "任务日志已有更新")
        write_json(path, event)
        self._record(event)

    def summary(self):
        # Omit the local input path and raw wish from shareable output.
        visible = ("mode", "proposal", "provider", "question", "plan", "result", "error")
        fields = {k: self.data[k] for k in visible if self.data.get(k) is not None}
        return {"state": self.state, "history": self.history, **fields}
