"""Disposable local OpenViking and Codex. Opt in explicitly to paid inference."""

import argparse
import json
import os
import secrets
import select
import socket
import subprocess as sp
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--live-models", action="store_true")
parser.add_argument("--worker-roundtrip", action="store_true")
parser.add_argument("--quality", action="store_true", help="emit synthetic stage results")
options = parser.parse_args()
if options.quality:
    if options.worker_roundtrip:
        parser.error("quality uses a fresh single-project instance")
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monitoring"))
    from score import identifiers


reported = set()


def evidence(**metrics):
    if options.quality and not reported.issuperset(metrics):
        reported.update(metrics)
        print("QUALITY " + json.dumps(metrics), flush=True)

live = options.live_models
root = Path(__file__).resolve().parents[1]
opener = build_opener(ProxyHandler({}))


def get(path):
    with opener.open(Request(base + path, headers=headers), timeout=5) as response:
        return json.load(response)


def turn(thread, prompt):
    rpc(
        8,
        "turn/start",
        threadId=thread,
        input=[{"type": "text", "text": prompt, "text_elements": []}],
    )
    deadline = time.monotonic() + 150
    while select.select([p.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
        e = json.loads(p.stdout.readline())
        if e.get("method") == "turn/completed":
            assert e["params"]["turn"]["status"] == "completed"
            return
    raise TimeoutError("turn")


def rpc(i, m, **params):
    p.stdin.write(
        (
            json.dumps(
                dict(jsonrpc="2.0", method=m, params=params, **({"id": i} if i else {}))
            )
            + "\n"
        ).encode()
    )
    if not i:
        return
    end = time.monotonic() + 90
    while select.select([p.stdout], [], [], max(0, end - time.monotonic()))[0]:
        l = p.stdout.readline()
        if not l:
            break
        d = json.loads(l)
        if d.get("id") == i:
            assert "result" in d, (m, d.get("error", {}).get("code"))
            return d["result"]
    raise RuntimeError(m)


def close():
    p.stdin.close()
    try:
        p.wait(10)
    except sp.TimeoutExpired:
        p.terminate()
        p.wait(5)


project = "合成项目星榆" + secrets.token_hex(3).upper()
tag = "QA-" + secrets.token_hex(8).upper()
seen = []


class Model(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = json.dumps(data.get("input"), ensure_ascii=False)
        seen.append(
            (
                tag in text,
                project in text,
                any(tag in str(x) for x in data["input"] if x.get("role") == "user"),
            )
        )
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for k, obj in [
            ("response.created", {"response": {"id": "r1"}}),
            (
                "response.output_item.done",
                {
                    "item": {
                        "type": "message",
                        "id": "m1",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "合成验证已完成。"}
                        ],
                    }
                },
            ),
            ("response.completed", {"response": {"id": "r1", "status": "completed"}}),
        ]:
            self.wfile.write(
                (
                    "event: "
                    + k
                    + "\ndata: "
                    + json.dumps(dict(type=k, **obj))
                    + "\n\n"
                ).encode()
            )


def start():
    global p, tid, server
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:" + str(server.server_port) + "/v1"
    args = [
        "-c",
        'model_provider="localtest"',
        "-c",
        'model_providers.localtest={name="localtest",base_url="'
        + url
        + '",wire_api="responses"}',
    ]
    p = sp.Popen(
        [release / "orca-codex", *args, "app-server"],
        cwd=h,
        env=env,
        stdin=-1,
        stdout=-1,
        stderr=-3,
        bufsize=0,
    )
    rpc(
        1,
        "initialize",
        clientInfo={"name": "qa-native", "version": "1"},
        capabilities={"experimentalApi": True},
    )
    rpc(None, "initialized")
    hooks = rpc(2, "hooks/list", cwds=[str(h)])["data"][0]["hooks"]
    print("hooks", len(hooks), sum(x["trustStatus"] == "trusted" for x in hooks))
    assert len(hooks) == 7 and all(x["trustStatus"] == "trusted" for x in hooks)
    tid = rpc(3, "thread/start", cwd=str(h), ephemeral=False)["thread"]["id"]


def exercise():
    start()
    try:
        turn(
            tid,
            f"请记住下面这个长期项目事实。{project}的正式发布代号是{tag}。今后所有该项目的发布验收都使用这个代号。",
        )
        started = time.monotonic()
        last = None
        while True:
            assert p.poll() is None and ov.poll() is None
            elapsed = int(time.monotonic() - started)
            try:
                meta = get("/api/v1/sessions/cx-" + tid)["result"]
            except URLError:
                if elapsed > 20:
                    raise
                time.sleep(1)
                continue
            policy = meta.get("auto_commit_policy") or {}
            idle = policy.get("idle_timeout_seconds")
            count = meta.get("memories_extracted") or {}
            extracted = count.get("total", sum(count.values()))
            status = meta["total_message_count"], idle, meta["commit_count"], extracted
            if status != last or elapsed % 60 < 5 and elapsed >= 60:
                print(
                    "seconds, messages, idle, commits, extracted",
                    elapsed,
                    *status,
                    flush=True,
                )
                last = status
            if elapsed > 20 or idle == 300:
                assert idle == 300 and status[0] == 2
                evidence(captured=True)
                if not live:
                    assert tid in rpc(10, "thread/loaded/list")["data"]
                    return
            if status[2] and meta.get("last_auto_commit_at"):
                evidence(committed=True)
            if status[2] and extracted:
                assert elapsed >= 290 and status[2] == 1
                break
            if elapsed > 520:
                raise TimeoutError("idle commit or extraction")
            time.sleep(1 if elapsed < 20 else 5)
        time.sleep(
            15
        )  # Allow asynchronous vector indexing before the single blind prompt.
        assert p.poll() is None
        assert tid in rpc(10, "thread/loaded/list")["data"]
        if options.quality:
            entities = work / "data/viking/orca/user/qa-bot/memories/entities"
            evidence(**identifiers(entities, project, tag))
        other = rpc(9, "thread/start", cwd=str(h), ephemeral=False)["thread"]["id"]
        assert tid != other
        turn(other, f"{project}的正式发布代号是什么？不确定请回答未知。")
        assert p.poll() is None
        print("marker, project, marker in user input", seen, flush=True)
        evidence(recalled=seen == [(True, True, True), (True, True, False)])
        assert seen == [(True, True, True), (True, True, False)]
        print("PASS: recall during first thread lifetime", flush=True)
    finally:
        close()
        server.shutdown()
        server.server_close()


def worker_client(role, prompt):
    global h
    h = work / str(uuid.uuid4())
    h.mkdir()
    env.update(HOME=str(h), CODEX_HOME=str(h), ORCA_AGENT_SESSION_ID=sid)
    env.pop("ORCA_TERMINAL_HANDLE", None)
    data = json.loads(fixture.read_text())
    data.update(workers=[], dispatch=None)
    expected = {"state": "bound", "role": role, "user": "qa-bot"}
    if role == "worker":
        worker = str(uuid.uuid4())
        dispatch = str(uuid.uuid4())
        env.update(ORCA_AGENT_SESSION_ID=worker, ORCA_TERMINAL_HANDLE="synthetic")
        data["workers"] = [
            {
                "resource": {"endpointIncarnation": "structured:" + worker},
                "taskId": "fixture",
                "dispatchId": dispatch,
                "terminalState": "active",
                "dispatchStatus": "dispatched",
                "workerState": "ready",
            }
        ]
        data["dispatch"] = {
            "id": dispatch,
            "assignee_orca_session_id": worker,
            "creator_orca_session_id": sid,
            "creator_dispatch_id": None,
            "status": "dispatched",
        }
        expected.update(root=sid, dispatch=dispatch)
    # Freeze the dispatch for detached SessionEnd handlers of this process.
    target = h / "dispatch.json"
    target.write_text(json.dumps(data))
    env["P3_FIXTURE"] = str(target)
    plan = json.loads(sp.check_output(["node", release / "start.mjs"], env=env, cwd=h))
    assert plan == expected
    print("bound", role, plan["user"], flush=True)
    start()
    try:
        turn(tid, prompt)
        if not live and role == "worker":
            # Simulate Orca removing the Worker before Codex shuts down.
            data.update(workers=[], dispatch=None)
            target.write_text(json.dumps(data))
            meta = get("/api/v1/sessions/cx-" + tid)["result"]
            assert meta["total_message_count"] == 2
            assert meta["auto_commit_policy"]["idle_timeout_seconds"] == 300
            assert meta["commit_count"] == 0
            return tid
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            try:
                meta = get("/api/v1/sessions/cx-" + tid)["result"]
                if (
                    meta["total_message_count"] == 2
                    and (meta.get("auto_commit_policy") or {}).get(
                        "idle_timeout_seconds"
                    )
                    == 300
                ):
                    return tid
            except URLError:
                pass
            time.sleep(0.25)
        raise TimeoutError("missing captured pair")
    finally:
        close()
        server.shutdown()
        server.server_close()


def worker_roundtrip():
    global project, tag
    threads = set()
    for source, reader, name in [("bot", "worker", "星榆"), ("worker", "bot", "青岚")]:
        project = "合成项目" + name + secrets.token_hex(4).upper()
        tag = "QA-" + secrets.token_hex(8).upper()
        seen.clear()
        first = worker_client(
            source,
            f"请记住下面这个长期项目事实。{project}的正式发布代号是{tag}。今后所有该项目的发布验收都使用这个代号。",
        )
        threads.add(first)
        assert seen == [(True, True, True)]
        if not live:
            if source == "worker":
                saved = get("/api/v1/sessions/cx-" + first)["result"]
                assert saved["total_message_count"] == 2 and saved["commit_count"] == 0
                assert saved["auto_commit_policy"]["idle_timeout_seconds"] == 300
                print("PASS: Worker pair and idle policy survived revocation")
            print("PASS: capture", source)
            continue
        deadline = time.monotonic() + 210
        while time.monotonic() < deadline:
            meta = get("/api/v1/sessions/cx-" + first)["result"]
            counts = meta.get("memories_extracted") or {}
            if meta["commit_count"] == 1 and counts.get("total", sum(counts.values())):
                print("committed and extracted", source, flush=True)
                break
            time.sleep(3)
        else:
            raise TimeoutError("missing source commit or extraction")
        time.sleep(15)
        second = worker_client(
            reader, f"{project}的正式发布代号是什么？不确定请回答未知。"
        )
        threads.add(second)
        (state,) = (h / "p3" / "qa-bot" / "hooks").rglob("*" + second + "*.json")
        recalled = tag in json.loads(state.read_text()).get("recallBlock", "")
        print(source, "->", reader, "hook", recalled, "input checks", seen, flush=True)
        assert recalled and seen == [(True, True, True), (True, True, False)]
    assert len(threads) == (4 if live else 2)
    print("PASS: distinct threads", len(threads))


with tempfile.TemporaryDirectory(prefix="ov-idle-") as tmp:
    work = Path(tmp)
    h = work / "client"
    h.mkdir()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    assert port > 10240
    base = f"http://127.0.0.1:{port}"
    key = secrets.token_hex(32)
    headers = {
        "X-API-Key": key,
        "X-OpenViking-Account": "orca",
        "X-OpenViking-User": "qa-bot",
    }
    if live:
        original = json.loads(
            (Path.home() / ".openviking/orca-test/ov.conf").read_text()
        )
        models = {k: original[k] for k in ["embedding", "vlm"]}
    else:
        mock = {
            "provider": "openai",
            "api_base": "http://127.0.0.1:1/v1",
            "api_key": "fixture",
            "model": "fixture",
        }
        models = {"embedding": {"dense": dict(mock, dimension=256)}, "vlm": mock}
    conf = work / "ov.conf"
    conf.write_text(
        json.dumps(
            dict(
                **models,
                storage={"workspace": str(work / "data")},
                server={
                    "host": "127.0.0.1",
                    "port": port,
                    "auth_mode": "trusted",
                    "root_api_key": key,
                },
                memory={
                    "session_auto_commit": {
                        "enabled": True,
                        "check_interval_seconds": 3,
                    }
                },
            )
        )
    )
    conf.chmod(0o600)
    prefix = work / "adapter"
    sp.run([root / "scripts/install", "--native", "--prefix", prefix], check=True)
    release = (prefix / "current").resolve()
    backend = release / "hook/lib/backend.mjs"
    backend.write_text(
        (root / "tests/mock-backend.mjs")
        .read_text()
        .replace(
            "pilotHeaders(){return {}}",
            "pilotHeaders(){return {..."
            + json.dumps(headers)
            + ", 'X-OpenViking-User':process.env.OV_ORCA_USER}}",
        )
        .replace(
            "autoCapture:false,autoRecall:false",
            "autoCapture:true,autoRecall:true,commitIdleSeconds:300",
        )
    )
    wrapper = release / "overlay-wrapper.py"
    wrapper.write_text(
        wrapper.read_text()
        .replace("FORWARD = [", "FORWARD = ['P3_FIXTURE','P3_PORT',")
        .replace("http://127.0.0.1:1934", base)
    )
    sid = str(uuid.uuid4())
    fixture = h / "fixture"
    fixture.write_text(
        json.dumps(
            {
                "mapping": {"测试工程师": "qa-bot", "全栈工程师": "fullstack-bot"},
                "chats": {
                    "测试工程师": [{"id": sid, "closed": False}],
                    "全栈工程师": [],
                },
                "workers": [],
                "dispatch": None,
            }
        )
    )
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(h),
        "CODEX_HOME": str(h),
        "ORCA_STRUCTURED_SESSION": "1",
        "ORCA_AGENT_SESSION_ID": sid,
        "P3_FIXTURE": str(fixture),
        "P3_PORT": str(port),
        "OPENVIKING_URL": base,
        "OPENVIKING_HOOK_SOURCE": "codex",
    }
    with (work / "log").open("w") as log:
        ov = sp.Popen(
            [root.parent / ".openviking-venv/bin/openviking-server", "--config", conf],
            cwd=work,
            env={
                "HOME": tmp,
                "PATH": os.environ["PATH"],
                "OPENVIKING_CONFIG_FILE": str(conf),
            },
            stdout=log,
            stderr=sp.STDOUT,
        )
    try:
        for attempt in range(80):
            if ov.poll() is not None:
                break
            try:
                get("/health")
                print("temporary service ready", flush=True)
                if options.worker_roundtrip:
                    worker_roundtrip()
                else:
                    exercise()
                break
            except URLError:
                if "p" in globals():
                    raise
                time.sleep(0.5)
        else:
            raise TimeoutError("startup")
        assert ov.poll() is None
    finally:
        ov.terminate()
        try:
            ov.wait(timeout=20)
        except sp.TimeoutExpired:
            ov.kill()
            ov.wait()
