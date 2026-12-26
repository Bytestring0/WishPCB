import json
import unittest
from copy import deepcopy
from pathlib import Path

from wishpcb.ir import Snapshot, length_nm
from wishpcb.review import WidthPlan


def history(number):
    root = Path(__file__).resolve().parents[1]
    return json.loads((root / "docs" / "evidence" / f"{number}.json").read_text(encoding="utf8"))


def tiny():
    """Synthetic connectivity fixture, no claimed checks or manufacturing data."""
    parts = {"source": {"out": "link"}, "sink": {"in": "link"}}
    return {"sch": parts, "pcb": deepcopy(parts),
            "pads": {"source.out": [0, 0, "link"], "sink.in": [20, 0, "link"]},
            "lines": [{"id": "l1", "net": "link", "layer": 1, "width": 8, "locked": False,
                       "from": [0, 0], "to": [20, 0]}],
            "outlines": [["R", -20, 40, 80, 80, 0, 0]],
            "hashes": {"x.epcb2": "a"*64, "x.esch2": "b"*64}}


class ReviewTests(unittest.TestCase):
    def test_exact_units(self):
        self.assertEqual(length_nm("16mil"), 406400)
        self.assertEqual(length_nm("0.4 mm"), 400000)
        self.assertEqual(length_nm("1nm"), 1)
        for bad in ("0.0000001mm", "-1mm", "0mil", "1", "NaNmm", "1e6nm"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                length_nm(bad)

    def test_replay_net(self):
        base = Snapshot.from_report(history("01"))
        plan = WidthPlan.propose(base, "16mil", net="MID")
        self.assertEqual(len(plan.unknown_locks), 3)
        self.assertEqual(plan.compare(base, Snapshot.from_report(history("02")))["protected_tracks"], 6)

    def test_net_edit_fails_segment_request(self):
        base = Snapshot.from_report(history("01"))
        uid = next(t.id for t in base.tracks if t.net == "MID")
        plan = WidthPlan.propose(base, "16mil", segment=uid)
        self.assertEqual((len(plan.before_nm), len(plan.recheck_ids)), (1, 3))
        with self.assertRaisesRegex(ValueError, "范围外"):
            plan.compare(base, Snapshot.from_report(history("02")))

    def test_different_topology_and_units(self):
        r = tiny()
        base = Snapshot.from_report(r)
        plan = WidthPlan.propose(base, "0.254mm", segment="l1")
        r["lines"][0]["width"] = 10
        r["hashes"]["x.epcb2"] = "c"*64
        self.assertTrue(plan.compare(base, Snapshot.from_report(r))["observed_fields_match"])

    def test_stable_under_reordering(self):
        r = history("01")
        base = Snapshot.from_report(r)
        r["lines"].reverse()
        r["sch"] = dict(reversed(list(r["sch"].items())))
        self.assertEqual(Snapshot.from_report(r).revision, base.revision)

    def test_locked_unknown_and_ambiguous_targets(self):
        r = tiny()
        r["lines"][0]["locked"] = True
        for target in (dict(net="link"), dict(segment="missing"), {}, dict(net="link", segment="l1")):
            with self.assertRaises(ValueError):
                WidthPlan.propose(Snapshot.from_report(r), "12mil", **target)

    def test_baseline_drift_and_wrong_result(self):
        r = tiny()
        base = Snapshot.from_report(r)
        plan = WidthPlan.propose(base, "12mil", net="link")
        r["hashes"]["x.esch2"] = "0"*64
        drifted = Snapshot.from_report(r)
        with self.assertRaisesRegex(ValueError, "失效"):
            plan.compare(drifted, drifted)
        with self.assertRaisesRegex(ValueError, "保护文件"):
            plan.compare(base, drifted)
        with self.assertRaisesRegex(ValueError, "目标线宽"):
            plan.compare(base, base)

    def test_bad_connectivity_and_duplicate_track(self):
        r = tiny()
        r["pcb"]["sink"]["in"] = "other"
        with self.assertRaises(ValueError):
            Snapshot.from_report(r)
        r = tiny()
        r["lines"] *= 2
        with self.assertRaises(ValueError):
            Snapshot.from_report(r)

    def test_locked_fields_cannot_move(self):
        r = tiny()
        base = Snapshot.from_report(r)
        plan = WidthPlan.propose(base, "12mil", net="link")
        r["lines"][0].update(width=12, layer=2)
        with self.assertRaisesRegex(ValueError, "其他属性"):
            plan.compare(base, Snapshot.from_report(r))
