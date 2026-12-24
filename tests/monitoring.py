import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monitoring"))
import monitor
from score import certified, identifiers


class Quality(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_matching(self):
        f = self.base / "a.md"
        f.write_text("Project QA-ABCD1")
        self.assertFalse(identifiers(self.base, "Project", "QA-ABCD")["exact"])
        f.write_text("Project QA-ABCD")
        self.assertTrue(identifiers(self.base, "Project", "QA-ABCD")["exact"])
        (self.base / "b.md").write_text("Project QA-INCORRECT")
        r = identifiers(self.base, "Project", "QA-ABCD")
        self.assertEqual(
            r,
            {
                "exact": False,
                "correct": 1,
                "produced": 2,
                "project_found": True,
                "tag_found": True,
                "conflict": True,
            },
        )

    def test_stats(self):
        self.assertFalse(certified(0, 0))
        self.assertFalse(certified(58, 58))
        self.assertTrue(certified(59, 59))
        self.assertFalse(certified(233, 240))
        self.assertTrue(certified(234, 240))

    def test_snapshot(self):
        d = self.base / "ops-bot/sessions/pi-abc"
        d.mkdir(parents=True)
        f = d / ".meta.json"
        f.write_text(
            json.dumps(
                {
                    "message_count": 1,
                    "auto_commit_policy": {"idle_timeout_seconds": 300},
                    "last_message_at": "1970-01-01T00:00:01Z",
                    "memories_extracted": {"total": 1},
                }
            )
        )
        row = monitor.inventory(self.base, 500)["ops-bot / OMP"]
        self.assertEqual((row["late"], row["pending"], row["extracted"]), (1, 1, 1))
        f.write_text("{")
        self.assertEqual(
            monitor.inventory(self.base, 500)["ops-bot / OMP"]["invalid"], 1
        )

    def test_missing_and_daily_lock(self):
        lines = ['QUALITY {"captured": true}', "unexpected"]
        self.assertFalse(monitor.parse(lines, True)["passed"])
        with (
            patch.object(monitor, "STATE", self.base),
            patch.object(monitor, "invoke", return_value=(lines, False)) as run,
        ):
            db = monitor.connect()
            for _ in range(2):
                monitor.evaluate(db, str(date.today()))
            self.assertEqual(run.call_count, 2)
            report, alerts = monitor.render(db, monitor.time.time())
            self.assertIn("0/1", report)
            self.assertTrue(alerts)
            db.close()


if __name__ == "__main__":
    unittest.main()
