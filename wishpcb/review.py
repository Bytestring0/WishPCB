"""Offline change preview and comparison. No CAD writes and no sign-off."""
from dataclasses import asdict, dataclass, replace

from .ir import Snapshot, ensure, length_nm


@dataclass(frozen=True)
class WidthPlan:
    revision: str
    net: str
    scope: str
    before_nm: tuple[tuple[str, int], ...]
    width_nm: int
    recheck_ids: tuple[str, ...]
    unknown_locks: tuple[str, ...]

    @classmethod
    def propose(cls, base: Snapshot, width: str, *, segment=None, net=None):
        ensure((segment is None) != (net is None), "仅能指定单段或整网之一")
        nm = length_nm(width)
        targets = [t for t in base.tracks if (t.id == segment if segment is not None else t.net == net)]
        ensure(targets, "所选目标不存在")
        ensure(not any(t.locked for t in targets), "目标包含锁定走线")
        writes = tuple((t.id, t.width_nm) for t in targets if t.width_nm != nm)
        ensure(writes, "目标宽度与基线相同")
        name = targets[0].net
        return cls(base.revision, name, "segment" if segment is not None else "net", writes, nm,
                   tuple(t.id for t in base.tracks if t.net == name),
                   tuple(t.id for t in targets if t.locked is None))

    def preview(self):
        return {**asdict(self), "schema_version": "0.1", "mode": "offline_review",
                "write_count": len(self.before_nm), "recheck_count": len(self.recheck_ids)}

    def compare(self, base: Snapshot, candidate: Snapshot):
        ensure(base.revision == self.revision, "计划已失效，需重新读取基线")
        ensure(base.terminals == candidate.terminals, "端点、网络或焊盘位置发生变化")
        ensure(base.outline_json == candidate.outline_json, "板框发生变化")
        old_files, new_files = dict(base.files), dict(candidate.files)
        ensure(old_files.keys() == new_files.keys(), "工程文件集合发生变化")
        for name, digest in old_files.items():
            if not name.lower().endswith((".epcb2", ".eprj3")):
                ensure(new_files[name] == digest, f"保护文件发生变化 {name}")
        before = {t.id: t for t in base.tracks}
        after = {t.id: t for t in candidate.tracks}
        ensure(before.keys() == after.keys(), "走线新增、删除或 ID 改变，需重新匹配")
        planned = dict(self.before_nm)
        for uid, old in before.items():
            current = after[uid]
            if uid not in planned:
                ensure(current == old, f"范围外走线变化 {uid}")
            else:
                ensure(current == replace(old, width_nm=self.width_nm),
                       f"目标线宽不符或其他属性改变 {uid}")
        return {"observed_fields_match": True, "candidate": candidate.revision,
                "protected_tracks": len(before) - len(planned)}
