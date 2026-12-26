"""Workflow tests. Mocked editor calls exercise recovery, never count as EDA runs."""
import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from wishpcb import jobs
from wishpcb.journal import Journal, exclusive, read
from wishpcb.verify import hashes


EXAMPLES = Path(__file__).resolve().parents[1] / "docs" / "evidence"
REQUEST = {"net": "MID", "width": "16mil"}


class DurableJobTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "job"
        self.source = Path(temp.name) / "input.json"
        self.source.write_bytes((EXAMPLES / "01.json").read_bytes())

    def test_three_process_replay(self):
        waiting = jobs.start(self.root, self.source, fields={"net": "MID"})
        self.assertEqual(waiting["state"], "waiting_input")
        self.assertIn("width", waiting["question"])
        planned = jobs.resume(self.root, fields={"width": "16mil"})
        self.assertEqual(planned["plan"]["write_count"], 3)
        result = jobs.resume(self.root, compare=EXAMPLES / "02.json")
        self.assertEqual(result["history"], ["received", "waiting_input", "specified", "planned", "compared"])
        self.assertEqual(result["result"]["protected_tracks"], 6)
        self.assertEqual(jobs.resume(self.root), result)
        self.assertNotIn(str(self.source), json.dumps(result))

    def test_offline_never_writes(self):
        jobs.start(self.root, self.source, fields=REQUEST)
        with self.assertRaises(ValueError):
            jobs.resume(self.root, apply=True)
        self.assertFalse((self.root / "candidate").exists())

    def test_no_expansion_after_preview(self):
        uid = next(t["id"] for t in read(self.source)["lines"] if t["net"] == "MID")
        jobs.start(self.root, self.source, fields={"segment": uid, "width": "16mil"})
        with self.assertRaises(ValueError):
            jobs.resume(self.root, fields=REQUEST)
        outcome = jobs.resume(self.root, compare=EXAMPLES / "02.json")
        self.assertEqual(outcome["state"], "failed")
        self.assertIn("范围外", outcome["error"])

    def test_stale_baseline_conflicts(self):
        jobs.start(self.root, self.source, fields=REQUEST)
        self.source.write_text("{}", encoding="utf8")
        result = jobs.resume(self.root, compare=EXAMPLES / "02.json")
        self.assertEqual(result["state"], "conflict")

    def test_wrong_checkpoint_fails(self):
        jobs.start(self.root, self.source, fields=REQUEST)
        (self.root / "baseline.json").write_bytes((EXAMPLES / "03.json").read_bytes())
        self.assertEqual(jobs.resume(self.root, compare=EXAMPLES / "02.json")["state"], "failed")

    def test_job_lock_and_sequence(self):
        jobs.start(self.root, self.source, fields=REQUEST)
        with exclusive(self.root), self.assertRaises(ValueError):
            jobs.resume(self.root)
        (self.root / "events" / "000002.json").unlink()
        with self.assertRaisesRegex(ValueError, "日志"):
            Journal(self.root)

    @patch("wishpcb.model._chat")
    def test_model_schema_repair_no_code(self, chat):
        chat.side_effect = [('{"code":"alert()"}', {}), (json.dumps(REQUEST), {"model": "test"})]
        result = jobs.start(self.root, self.source, wish="将 MID 整网加宽到 16mil")
        self.assertEqual(result["state"], "planned")
        self.assertEqual(result["provider"]["attempts"], 2)
        self.assertEqual(chat.call_count, 2)

    @patch("wishpcb.model._chat", return_value=('{"blocked":"不支持"}', {}))
    def test_unsupported(self, _):
        self.assertEqual(jobs.start(self.root, self.source, wish="换封装")["state"], "unsupported")

    @patch("wishpcb.model._chat", return_value=('{"segment":"made-up","width":"16mil"}', {}))
    def test_model_invented_target(self, chat):
        self.assertEqual(jobs.start(self.root, self.source, wish="加宽到 16mil")["state"], "failed")
        self.assertEqual(chat.call_count, 2)

    @patch("wishpcb.model._chat", return_value=('{"net":"MID","width":"16mil"}', {}))
    def test_no_model_rounding(self, chat):
        result = jobs.start(self.root, self.source, wish="整网 MID 线宽改到 0.4mm")
        self.assertEqual(result["state"], "failed")
        self.assertEqual(chat.call_count, 2)

    def mock_project(self):
        self.project = self.root.parent / "tiny" / "tiny.eprj3"
        self.project.parent.mkdir()
        self.project.write_text('{"profile":{"pcbs":{"pcb1":{}}}}', encoding="utf8")
        self.original = hashes(self.project.parent)
        report = read(self.source)
        for t in report["lines"]:
            t["locked"] = False
        def read_fixture(index, dest):
            jobs.write_json(dest, report)
            return report

        with patch("wishpcb.jobs.inspect", side_effect=read_fixture):
            result = jobs.start(self.root, self.project, fields=REQUEST)
        self.assertEqual(result["state"], "planned")

    def test_timeout_does_not_repeat_write(self):
        self.mock_project()
        with patch("wishpcb.eda.run_editor", side_effect=subprocess.TimeoutExpired("test", 5)) as tool:
            outcome = jobs.resume(self.root, apply=True)
            self.assertEqual(outcome["state"], "unknown")
            with self.assertRaises(ValueError):
                jobs.resume(self.root, apply=True)
            candidate = jobs.candidate_index(self.root, self.project)
            with patch("wishpcb.eda.cli", return_value=[{"path": str(candidate), "status": "alive"}]):
                with self.assertRaisesRegex(ValueError, "会话"):
                    jobs.resume(self.root, recheck=True)
            with patch("wishpcb.eda.cli", return_value=[]), patch(
                    "wishpcb.jobs.verify_candidate", side_effect=ValueError("partial write")):
                self.assertEqual(jobs.resume(self.root, recheck=True)["state"], "failed")
            self.assertEqual(tool.call_count, 1)
        self.assertEqual(hashes(self.project.parent), self.original)

    def test_interrupted_process_stops_at_unknown(self):
        self.mock_project()
        with patch("wishpcb.eda.run_editor", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                jobs.resume(self.root, apply=True)
        self.assertEqual(Journal(self.root).state, "writing")
        self.assertEqual(jobs.resume(self.root)["state"], "unknown")

    def test_interrupted_readback_can_resume_without_rewriting(self):
        self.mock_project()
        with patch("wishpcb.eda.run_editor") as tool, patch(
                "wishpcb.jobs.verify_candidate", side_effect=[RuntimeError(), ValueError("test stop")]):
            with self.assertRaisesRegex(ValueError, "resume"):
                jobs.resume(self.root, apply=True)
            self.assertEqual(Journal(self.root).state, "staged")
            with patch("wishpcb.eda.cli", return_value=[]):
                self.assertEqual(jobs.resume(self.root)["state"], "failed")
            self.assertEqual(tool.call_count, 1)

    def test_protect_source_from_job_directory(self):
        self.mock_project()
        with self.assertRaises(ValueError):
            jobs.start(self.project.parent / "nested", self.project, fields=REQUEST)
        self.assertEqual(hashes(self.project.parent), self.original)
