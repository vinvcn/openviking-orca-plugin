"""Local-only Orca memory inventory and daily synthetic evaluation."""

import argparse
import fcntl
import http.client
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from dashboard import page
from score import certified

BASE = Path.home() / ".openviking"
STATE = BASE / "orca-monitoring"
ROOT = Path(__file__).resolve().parents[1]
BOTS = ("qa-bot", "fullstack-bot", "code-bot", "ops-bot")
HOSTS = {"cx": "Codex", "pi": "OMP"}
STAGES = ("captured", "committed", "exact", "recalled", "answered")
SCENARIO = "cross-v2"
CASES = ("release", "decision", "preference", "correction")


def plan(index):
    return {
        "source": ("Codex", "OMP")[index % 2],
        "case": CASES[(index // 2) % len(CASES)],
    }


def inventory(root, now):
    rows = {}
    for bot in BOTS:
        folder = root / bot / "sessions"
        for prefix, host in HOSTS.items():
            row = rows[bot + " / " + host] = dict.fromkeys(
                (
                    "sessions",
                    "empty",
                    "auto",
                    "extracted",
                    "pending",
                    "late",
                    "invalid",
                ),
                0,
            )
            for session in folder.glob(prefix + "-*"):
                path = session / ".meta.json"
                try:
                    if not path.resolve().is_relative_to(root.resolve()):
                        raise ValueError
                    m = json.loads(path.read_text())
                    count = int(
                        m.get("total_message_count") or m.get("message_count") or 0
                    )
                    pending = any(
                        int(m.get(k) or 0) > 0
                        for k in ("pending_tokens", "message_count")
                    )
                    idle = int(
                        (m.get("auto_commit_policy") or {}).get("idle_timeout_seconds")
                        or 0
                    )
                    late = False
                    if pending:
                        stamp = datetime.fromisoformat(m["last_message_at"])
                        if not stamp.tzinfo or idle <= 0:
                            raise ValueError
                        late = now > stamp.timestamp() + idle + 180
                    counts = m.get("memories_extracted") or {}
                    total = int(
                        counts["total"] if "total" in counts else sum(counts.values())
                    )
                    row["sessions"] += 1
                    row["empty"] += count == 0
                    row["auto"] += bool(m.get("last_auto_commit_at"))
                    row["extracted"] += total > 0
                    row["pending"] += pending
                    row["late"] += late
                except (OSError, KeyError, ValueError, TypeError, AttributeError):
                    row["invalid"] += 1
    return rows


def scan():
    base = BASE / "orca-test"
    cfg = json.loads((base / "ov.conf").read_text())
    root = base / cfg["storage"]["workspace"] / "viking/orca/user"
    if cfg["server"]["port"] != 1934 or not root.is_dir():
        raise RuntimeError("Unexpected OpenViking workspace")
    conn = http.client.HTTPConnection("127.0.0.1", 1934, timeout=4)
    try:
        healthy = (
            conn.request("GET", "/health") is None and conn.getresponse().status == 200
        )
    except (OSError, http.client.HTTPException):
        healthy = False
    finally:
        conn.close()
    return {"healthy": healthy, "rows": inventory(root, time.time())}


def connect():
    STATE.mkdir(mode=0o700, exist_ok=True)
    if (
        STATE.is_symlink()
        or STATE.stat().st_uid != os.getuid()
        or STATE.stat().st_mode & 0o077
    ):
        raise PermissionError("Require private monitoring directory")
    db = sqlite3.connect(STATE / "metrics.sqlite", timeout=15)
    db.execute(
        "CREATE TABLE IF NOT EXISTS snapshots(ts INTEGER PRIMARY KEY, data TEXT)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS runs(day TEXT PRIMARY KEY, scenario TEXT, data TEXT)"
    )
    return db


def parse(lines, success):
    result = {}
    for line in lines:
        if line.startswith("QUALITY "):
            for key, val in json.loads(line[8:]).items():
                if (
                    key
                    in (*STAGES, "literal", "tag_found", "project_found", "conflict")
                    and type(val) is bool
                ):
                    result[key] = val
                if key == "judge" and val in (
                    "PASS",
                    "FAIL",
                    "UNSURE",
                    "ERROR",
                    "MISSING",
                ):
                    result[key] = val
                if key in ("correct", "produced") and type(val) is int and val >= 0:
                    result[key] = val
    result["passed"] = success and all(result.get(k) for k in STAGES)
    result["status"] = (
        "通过"
        if result["passed"]
        else next((k for k in STAGES if not result.get(k)), "执行异常")
    )
    return result


def invoke(args, timeout, sample=None):
    with tempfile.TemporaryDirectory(prefix="ov-eval-") as tmp:
        env = dict(os.environ, TMPDIR=tmp)
        env.pop("OV_SAMPLE_PATH", None)
        if sample:
            env["OV_SAMPLE_PATH"] = str(sample)
        proc = subprocess.Popen(
            [sys.executable, *args],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            text=True,
        )
        try:
            out = proc.communicate(timeout=timeout)[0]
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            out = proc.communicate()[0]
        return out.splitlines(), proc.returncode == 0


def evaluate(db, day):
    with db:
        db.execute("BEGIN IMMEDIATE")
        index = db.execute(
            "SELECT count(*) FROM runs WHERE scenario=?", (SCENARIO,)
        ).fetchone()[0]
        spec = plan(index)
        inserted = db.execute(
            "INSERT OR IGNORE INTO runs VALUES(?,?,?)",
            (
                day,
                SCENARIO,
                json.dumps({**spec, "status": "运行中", "start": time.time()}),
            ),
        )
    if not inserted.rowcount:
        print("已登记今日验收，不重复调用模型")
        return False
    result = {"status": "执行异常"}
    try:
        samples = STATE / "samples"
        samples.mkdir(mode=0o700, exist_ok=True)
        for path in samples.glob("????-??-??.json"):
            if path.stat().st_mtime < time.time() - 90 * 86400:
                path.unlink()
        result = parse(
            *invoke(
                [
                    "tests/idle-instance.py",
                    "--quality",
                    "--live-models",
                    "--source",
                    spec["source"],
                    "--case",
                    spec["case"],
                ],
                850,
                samples / (day + ".json"),
            )
        )
        result["omp_mock"] = invoke(["tests/native.py", "--omp-done"], 400)[1]
    finally:
        with db:
            db.execute(
                "UPDATE runs SET data=? WHERE day=?",
                (json.dumps({**spec, **result}), day),
            )
    return True


def completed(db, now):
    rows = []
    for day, raw in db.execute(
        "SELECT day,data FROM runs WHERE scenario=? ORDER BY day", (SCENARIO,)
    ):
        r = json.loads(raw)
        if r["status"] == "运行中" and now - r["start"] > 1400:
            r["status"] = "中断"
        rows.append((day, r))
    return rows


def rate(k, n):
    return f"{k}/{n} ({k / n:.1%})" if n else "暂无样本"


def render(db, now):
    today = datetime.fromtimestamp(now).date()
    lines = [
        "# OpenViking 记忆质量",
        "",
        datetime.fromtimestamp(now).isoformat(timespec="seconds"),
    ]
    alerts = []
    last = db.execute(
        "SELECT ts,data FROM snapshots ORDER BY ts DESC LIMIT 1"
    ).fetchone()
    if last:
        ts, raw = last
        data = json.loads(raw)
        if now - ts > 900:
            alerts.append("观测超过 15 分钟未刷新")
        if not data.get("healthy"):
            alerts.append("本机服务或采集异常")
        lines += [
            "",
            "## 本机生产会话快照",
            "",
            "最近采样 " + datetime.fromtimestamp(ts).isoformat(timespec="seconds"),
            "按会话统计历史存量。自动提交和生成记忆均指至少发生过一次，空会话也计入总数。",
            "",
            "|身份 / 宿主|总数|空会话|自动提交|生成记忆|待提交|超时|元数据异常|",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for name, row in data.get("rows", {}).items():
            lines.append("|" + name + "|" + "|".join(map(str, row.values())) + "|")
            if row["late"] or row["invalid"]:
                alerts.append(f"{name} 超时 {row['late']}，元数据异常 {row['invalid']}")
    else:
        alerts.append("尚未采样")
    lines += [
        "",
        "## 近 30 个自然日 · 隔离合成验收",
        "",
        "每天一轮，Codex 与 OMP 轮换写入，另一端从新会话读取。规则和语义评审均通过才计入提取成功。",
        "合成样本只衡量指定场景。盲答使用独立推理请求。OMP 模拟末轮单列。",
        "",
    ]
    all_runs = completed(db, now)
    runs = [
        (day, r)
        for day, r in reversed(all_runs)
        if day >= str(today - timedelta(days=29))
    ]
    done = [r for _, r in runs if r["status"] != "运行中"]
    if runs and runs[0][1]["status"] not in ("运行中", "通过"):
        alerts.append("最近验收未通过，请检查阶段明细")
    if runs and runs[0][1].get("omp_mock") is False:
        alerts.append("OMP 模拟回归失败")
    latest = db.execute("SELECT max(day) FROM runs").fetchone()[0]
    if not runs and latest == str(today):
        lines.append("今日已按旧版本登记，新评分从下一轮开始。")
    if not latest or latest < str(today - timedelta(days=1)):
        alerts.append("近期无合成验收")
    for key, label in zip(
        (*STAGES, "passed"),
        ("采集", "自动提交", "提取完整率", "编号注入", "盲答正确", "全链路"),
    ):
        lines.append(
            "- " + label + " " + rate(sum(bool(r.get(key)) for r in done), len(done))
        )
    lines.append(
        "- 项目与编号配对精确率 "
        + rate(
            sum(r.get("correct", 0) for r in done),
            sum(r.get("produced", 0) for r in done),
        )
    )
    lines += [
        "",
        "固定每 90 轮评估合成提取成功率，单侧置信水平 95%。样本须独立且配置稳定。",
    ]
    historic = [r for _, r in all_runs if r["status"] != "运行中"]
    old = db.execute(
        "SELECT count(*) FROM runs WHERE scenario<>?", (SCENARIO,)
    ).fetchone()[0]
    lines.append(f"历史版本另存 {old} 轮，不并入本期。")
    for source in ("Codex", "OMP"):
        group = [r for r in done if r["source"] == source]
        lines.append(
            source
            + " 写入后跨端通过 "
            + rate(sum(bool(r.get("passed")) for r in group), len(group))
        )
    lines.append(f"当前批次 {len(historic) % 90}/90")
    if len(historic) >= 90:
        end = len(historic) // 90 * 90
        k = sum(bool(r.get("exact")) for r in historic[end - 90 : end])
        lines.append(
            "上个完整批次 "
            + rate(k, 90)
            + ("，合成提取支持达到 95%" if certified(k, 90) else "，尚不能证明达到 95%")
        )
    lines += [
        "",
        "|日期|写入端|场景|结果|规则|评审|注入|盲答|OMP 模拟|人工复核|",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for d, r in runs:
        status = {
            "exact": "提取未通过",
            "captured": "采集未确认",
            "committed": "提交未确认",
            "recalled": "召回未确认",
            "answered": "盲答未通过",
        }.get(r["status"], r["status"])
        flags = [
            {True: "通过", False: "失败"}.get(r.get(k), "未测")
            for k in ("literal", "recalled", "answered", "omp_mock")
        ]
        lines.append(
            "|"
            + "|".join(
                [
                    d,
                    r["source"],
                    r["case"],
                    status,
                    flags[0],
                    r.get("judge", "未测"),
                    *flags[1:],
                    r.get("manual", "未复核"),
                ]
            )
            + "|"
        )
    lines[3:3] = ["", "**提醒**　" + (" / ".join(alerts) or "暂无运行异常")]
    return "\n".join(lines) + "\n", alerts


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("scan", "evaluate", "report", "audit"))
    parser.add_argument("--day", type=date.fromisoformat)
    parser.add_argument("--verdict", choices=["PASS", "FAIL", "UNSURE"])
    args = parser.parse_args()
    with closing(connect()) as db:
        run(args, db, parser)


def run(args, db, parser):
    action = args.command
    now = int(time.time())
    if action == "scan":
        try:
            data = scan()
        except (OSError, ValueError, RuntimeError, KeyError):
            data = {"healthy": False}
        with db:
            db.execute(
                "INSERT OR REPLACE INTO snapshots VALUES(?,?)", (now, json.dumps(data))
            )
            db.execute("DELETE FROM snapshots WHERE ts<?", (now - 86400 * 90,))
    if action == "evaluate" and not evaluate(
        db, str(datetime.fromtimestamp(now).date())
    ):
        return
    if action == "audit":
        if not args.day or not args.verdict:
            parser.error("audit requires --day YYYY-MM-DD --verdict PASS|FAIL|UNSURE")
        with db:
            updated = db.execute(
                "UPDATE runs SET data=json_set(data,'$.manual',?) WHERE day=? AND scenario=? AND json_extract(data,'$.status')!='运行中'",
                (args.verdict, str(args.day), SCENARIO),
            )
            if not updated.rowcount:
                parser.error("No completed sample")
    with (STATE / ".report.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        report, alerts = render(db, time.time())
        with tempfile.NamedTemporaryFile(mode="w", dir=STATE, delete=False) as tmp:
            tmp.write(report)
        os.replace(tmp.name, STATE / "latest.md")
        with tempfile.NamedTemporaryFile(mode="w", dir=STATE, delete=False) as tmp:
            tmp.write(page(db, time.time(), report))
        os.replace(tmp.name, STATE / "index.html")
    if action == "report":
        print(report)
    elif alerts:
        print(" / ".join(alerts), file=sys.stderr)
    if action == "evaluate" and any("未通过" in a or "回归失败" in a for a in alerts):
        raise SystemExit(1)
    if action == "scan" and not data["healthy"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
