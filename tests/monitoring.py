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

    def test_exact_boundaries_and_negative(self):
        import score

        for s in ("QA-12345", "notQA-1234", "QA-1234-2", "QA-1234_2"):
            self.assertFalse(score.contains_tag(s, "QA-1234"))
        self.assertTrue(score.contains_tag("编号是QA-1234。", "QA-1234"))
        for s in (
            "星榆的发布编号不是 QA-1234。",
            "星榆已废弃 QA-1234。",
            "星榆正在开发，其他项目使用 QA-1234",
        ):
            self.assertFalse(score.match([s], "星榆", "QA-1234")["exact"])

    def test_semantic_gate(self):
        import score

        f = self.base / "entity.md"
        f.write_text("星榆的发布编号是 QA-1234")
        for verdict in ("PASS", "FAIL", "UNSURE", "ERROR"):
            with patch.object(score, "judge", return_value=verdict):
                result = score.assess(self.base, "星榆", "QA-1234", "fact", {})
                self.assertEqual(result["exact"], verdict == "PASS")
        f.write_text("星榆的发布编号不是 QA-1234")
        with patch.object(score, "judge", return_value="PASS"):
            self.assertFalse(
                score.assess(self.base, "星榆", "QA-1234", "fact", {})["exact"]
            )
        with patch.object(score, "request_model", return_value="UNKNOWN") as ask:
            score.blind({}, "what?", ["no evidence"])
            self.assertNotIn("QA-1234", str(ask.call_args))

    def test_judge_and_answer_protocol(self):
        import score

        config = {
            "model": "fixture",
            "provider": "openai",
            "api_base": "http://127.0.0.1:1/v1",
            "api_key": "fixture",
        }
        with patch.object(score.http.client, "HTTPConnection") as client:
            conn = client.return_value
            res = conn.getresponse.return_value
            res.status = 200
            res.read.side_effect = [
                json.dumps({"choices": [{"message": {"content": x}}]}).encode()
                for x in ("PASS", "QA-1234", "PASS maybe")
            ]
            self.assertEqual(score.judge(config, "fact", ["sample"]), "PASS")
            self.assertEqual(score.blind(config, "question", ["sample"]), "QA-1234")
            self.assertEqual(conn.request.call_args.args[1], "/v1/chat/completions")
            self.assertNotIn("QA-1234", conn.request.call_args.args[2])
            self.assertEqual(score.judge(config, "fact", ["sample"]), "ERROR")

    def test_audit_preserves_score(self):
        day = str(date.today())
        metrics = dict.fromkeys(monitor.STAGES, True)
        lines = [
            "QUALITY "
            + json.dumps(
                {
                    **metrics,
                    "judge": "PASS",
                    "literal": True,
                    "correct": 1,
                    "produced": 1,
                }
            )
        ]
        with (
            patch.object(monitor, "STATE", self.base),
            patch.object(monitor, "invoke", return_value=(lines, True)),
            patch.object(
                sys, "argv", ["monitor", "audit", "--day", day, "--verdict", "FAIL"]
            ),
        ):
            db = monitor.connect()
            monitor.evaluate(db, day)
            monitor.main()
            raw = db.execute("SELECT data FROM runs").fetchone()[0]
            self.assertEqual(json.loads(raw)["manual"], "FAIL")
            self.assertTrue(json.loads(raw)["passed"])
            self.assertIn("FAIL", (self.base / "index.html").read_text())
            db.close()

    def test_timeout_cleanup(self):
        code = "import tempfile,time,pathlib; print(tempfile.mkdtemp(),flush=True); time.sleep(15)"
        lines, ok = monitor.invoke(["-c", code], 1)
        self.assertFalse(ok)
        self.assertFalse(Path(lines[0]).parent.exists())

    def test_interrupted_ninetieth(self):
        from datetime import timedelta

        with patch.object(monitor, "STATE", self.base):
            db = monitor.connect()
            now = monitor.time.time()
            for i in range(90):
                row = monitor.plan(i)
                if i < 89:
                    row.update(status="通过", exact=True, passed=True)
                else:
                    row.update(status="运行中", start=now - 1450)
                db.execute(
                    "INSERT INTO runs VALUES(?,?,?)",
                    (
                        str(date.today() - timedelta(days=89 - i)),
                        monitor.SCENARIO,
                        json.dumps(row),
                    ),
                )
            report, alerts = monitor.render(db, now)
            self.assertIn("89/90", report)
            self.assertIn("29/30", report)
            self.assertIn("中断", report)
            self.assertTrue(alerts)
            self.assertIn("89/90", monitor.page(db, now, report))
            db.close()

    def test_rotation_and_history(self):
        self.assertEqual(len({tuple(monitor.plan(i).values()) for i in range(8)}), 8)
        with (
            patch.object(monitor, "STATE", self.base),
            patch.object(monitor, "invoke") as call,
        ):
            db = monitor.connect()
            day = str(date.today())
            db.execute("INSERT INTO runs VALUES(?,?,?)", (day, "v1", "{}"))
            db.commit()
            monitor.evaluate(db, day)
            call.assert_not_called()
            self.assertIn("历史版本另存 1", monitor.render(db, monitor.time.time())[0])
            db.close()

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
