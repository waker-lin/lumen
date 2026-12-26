import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import monitor as m


class Tests(unittest.TestCase):
    def setUp(self):
        self.state = {}

    def tick(self, t, free=10000, busy=1, temp=40, disk=50):
        card = None if free is None else dict(free_mib=free, busy_pct=busy, temp_c=temp)
        self.state, events = m.evaluate(dict(gpus={"0": card}, disk_pct=disk),
                                        self.state, t)
        return events

    def test_idle(self):
        for t in range(0, 300, 60):
            self.assertEqual(self.tick(t), [])
        self.assertEqual(self.tick(300), ["gpu0.idle:started"])
        self.assertEqual(self.tick(360), [])
        self.assertEqual(self.tick(420, busy=5), ["gpu0.idle:cleared"])

    def test_gap(self):
        self.tick(0)
        self.assertEqual(self.tick(400), [])

    def test_missing(self):
        self.assertEqual(self.tick(0, None), ["gpu0.unavailable:started"])
        self.assertEqual(self.tick(60, None), [])
        self.assertEqual(self.tick(120), ["gpu0.unavailable:cleared"])

    def test_heat(self):
        for t in (0, 60, 120):
            self.tick(t, temp=86)
        self.assertEqual(self.tick(180, temp=86), ["gpu0.hot:started"])
        self.assertEqual(self.tick(240, None), ["gpu0.unavailable:started"])

    def test_disk(self):
        self.assertEqual(self.tick(0, disk=90), ["disk.90:started"])
        self.assertEqual(self.tick(60, disk=95), ["disk.95:started"])

    def test_gpu(self):
        self.assertEqual(m.CARDS, (0, 1, 3))
        with patch.object(m.subprocess, "check_output",
                          side_effect=["3, 720, 90, 71", "N/A", "2, 720, 90, 71"]):
            self.assertEqual(m.gpu(3)["temp_c"], 71)
            self.assertIsNone(m.gpu(3))
            self.assertIsNone(m.gpu(3))

    def test_job(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, "ROOT", Path(tmp)):
            for code in (0, 7):
                self.assertEqual(m.run_job([sys.executable, "-c", "exit(%d)" % code]), code)
            records = [json.loads(p.read_text()) for p in Path(tmp).glob("job-*")]
            self.assertEqual(sorted(r["status"] for r in records), ["failed", "success"])
            self.assertNotIn("exit(", str(records))

    def test_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "test.json"
            cfg.write_text(json.dumps(dict(disk_path=tmp, state_dir=tmp)))
            self.assertEqual(m.settings(cfg), (Path(tmp), Path(tmp)))
            cfg.write_text(json.dumps(dict(disk_path="relative", state_dir=tmp)))
            with self.assertRaises(ValueError):
                m.settings(cfg)
