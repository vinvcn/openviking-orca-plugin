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
from datetime import datetime, timedelta
from pathlib import Path

from dashboard import page
from score import certified

BASE = Path.home() / ".openviking"
STATE = BASE / "orca-monitoring"
ROOT = Path(__file__).resolve().parents[1]
BOTS = ("qa-bot", "fullstack-bot", "code-bot", "ops-bot")
HOSTS = {"cx": "Codex", "pi": "OMP"}
STAGES = ("captured", "committed", "exact", "recalled")
SCENARIO = "codex-project-v1"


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
                    key in (*STAGES, "tag_found", "project_found", "conflict")
                    and type(val) is bool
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


def invoke(args, timeout):
    proc = subprocess.Popen(
        [sys.executable, *args],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        text=True,
    )
    try:
        out = proc.communicate(timeout=timeout)[0]
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out = proc.communicate()[0]
    return out.splitlines(), proc.returncode == 0


def evaluate(db, day):
    with db:
        inserted = db.execute(
            "INSERT OR IGNORE INTO runs VALUES(?,?,?)",
            (day, SCENARIO, json.dumps({"status": "运行中", "start": time.time()})),
        )
    if not inserted.rowcount:
        print("已登记今日验收，不重复调用模型")
        return
    result = {"status": "执行异常"}
    try:
        result = parse(
            *invoke(["tests/idle-instance.py", "--quality", "--live-models"], 850)
        )
        result["omp_mock"] = invoke(["tests/native.py", "--omp-done"], 400)[1]
    finally:
        with db:
            db.execute("UPDATE runs SET data=? WHERE day=?", (json.dumps(result), day))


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
        "每轮一个随机项目和发布编号。真实提取模型，模拟 Codex 回复。仅检验实体编号及新线程上下文。",
        "OMP 单列模拟末轮回归。真实业务准确率、跨身份泄漏和最终回答未测。",
        "",
    ]
    runs = [
        (d, json.loads(raw))
        for d, raw in db.execute(
            "SELECT day,data FROM runs WHERE scenario=? AND day>=? ORDER BY day DESC",
            (SCENARIO, str(today - timedelta(days=29))),
        )
    ]
    for day, r in runs:
        if r["status"] == "运行中" and now - r["start"] > 1400:
            r["status"] = "中断"
    done = [r for _, r in runs if r["status"] != "运行中"]
    if runs and runs[0][1]["status"] not in ("运行中", "通过"):
        alerts.append("最近验收未通过，请检查阶段明细")
    if runs and runs[0][1].get("omp_mock") is False:
        alerts.append("OMP 模拟回归失败")
    if not runs or runs[0][0] < str(today - timedelta(days=1)):
        alerts.append("近期无合成验收")
    for key, label in zip(
        (*STAGES, "passed"),
        ("采集", "自动提交", "实体编号完整匹配", "自动召回", "全链路"),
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
        "滚动窗口仅看趋势。固定每 90 轮独立评估实体编号完整匹配率，单侧置信水平 95%。",
    ]
    historic = [
        json.loads(raw)
        for (raw,) in db.execute(
            "SELECT data FROM runs WHERE scenario=? ORDER BY day", (SCENARIO,)
        )
    ]
    if historic and historic[-1]["status"] == "运行中":
        historic.pop()
    lines.append(f"当前批次 {len(historic) % 90}/90")
    if len(historic) >= 90:
        end = len(historic) // 90 * 90
        k = sum(bool(r.get("exact")) for r in historic[end - 90 : end])
        lines.append(
            "上个完整批次 "
            + rate(k, 90)
            + ("，支持达到 95%" if certified(k, 90) else "，尚不能证明达到 95%")
        )
    lines += [
        "",
        "|日期|结果或首个未通过阶段|项目原文|编号原文|冲突编号|OMP 模拟末轮|",
        "|---|---|---|---|---|---|",
    ]
    for d, r in runs:
        flags = [
            {True: "有", False: "无"}.get(r.get(field), "未记录")
            for field in ("project_found", "tag_found", "conflict")
        ]
        status = {
            "exact": "实体未精确匹配",
            "committed": "自动提交未确认",
            "captured": "采集未确认",
            "recalled": "召回未确认",
        }.get(r["status"], r["status"])
        omp = {True: "通过", False: "失败"}.get(r.get("omp_mock"), "未测")
        lines.append("|" + "|".join([d, status, *flags, omp]) + "|")
    lines[3:3] = ["", "**提醒**　" + (" / ".join(alerts) or "暂无运行异常")]
    return "\n".join(lines) + "\n", alerts


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("scan", "evaluate", "report"))
    action = parser.parse_args().command
    db = connect()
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
    if action == "evaluate":
        evaluate(db, str(datetime.fromtimestamp(now).date()))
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
