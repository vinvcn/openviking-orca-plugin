"""Real QA find + disposable Codex app-server with a loopback model. No agent send."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import sys, shutil, json, os, re, select, subprocess, threading, time

root = Path(__file__).resolve().parents[1]
pending = "--mock-find-pending" in sys.argv
find = pending or "--mock-find" in sys.argv
worker = find or "--mock-worker" in sys.argv
decision = "--mock-bot-policy" in sys.argv
repeat = decision or "--mock-bot" in sys.argv
if worker or repeat:
    sid = "fixture-parent"
    policy = dict(
        enabled=True,
        sharedCodexHome=True,
        isolatedAgentHomes=True,
        allowedRootSessions=[sid],
        filterQaThreadMcp=True,
        preserveCodexHistorySessions=[sid],
    )
else:
    actual = Path.home() / ".openviking/orca-adapter"
    policy = json.loads((actual / "policy.json").read_text())
    sid = policy["allowedRootSessions"][1]
seen = []
current = []
calls = []
guided = []
queries = {"蓝杉发布代号": "TEST12345", "赤松回归代号": "DEMO67890"}
task = (
    (root / "docs/worker-find-task.md").read_text()
    if find
    else "蓝杉 赤松，禁止使用工具"
)


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = json.dumps(data.get("input"), ensure_ascii=False)
        if self.path == "/mcp":
            method = data.get("method")
            if "id" not in data:
                self.send_response(202)
                self.end_headers()
                return
            if method == "initialize":
                result = dict(
                    protocolVersion=data["params"]["protocolVersion"],
                    capabilities=dict(tools={}),
                    serverInfo=dict(name="fixture", version="1"),
                )
            elif method == "tools/call":
                params = data["params"]
                args = params["arguments"]
                calls.append((params["name"], args, (h / "ready").exists()))
                query = args["query"]
                result = dict(
                    content=[dict(type="text", text=query + " " + queries[query])]
                )
            else:
                result = {}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(dict(jsonrpc="2.0", id=data["id"], result=result)).encode()
            )
            return
        guided.append("OpenViking 按需检索" in text)
        if find and not seen:
            assert "mcp__openviking_memory" in text and task in [
                c.get("text")
                for x in data["input"]
                if x.get("role") == "user"
                for c in x["content"]
            ]
        seen.append(
            ("control-19" in text, len(set(re.findall(r"[A-Z]{4}[0-9]{5}", text))))
        )
        if repeat:
            items = data["input"]
            # Only count fragments after the last assistant response.
            start = max(
                (j + 1 for j, x in enumerate(items) if x.get("role") == "assistant"),
                default=0,
            )
            fresh = json.dumps(items[start:])
            current.append(
                tuple(fresh.count(t) for t in ("control-19", "TEST12345", "DEMO67890"))
            )
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        item = dict(
            type="message",
            id="m1",
            role="assistant",
            content=[dict(type="output_text", text="OK")],
        )
        if (find and len(seen) == 1) or (decision and len(seen) == 3):
            item = dict(
                type="custom_tool_call",
                id="ctc_1",
                call_id="call_1",
                namespace="functions",
                name="exec",
                input='for(const query of ["蓝杉发布代号","赤松回归代号"]) text(await tools.mcp__openviking_memory__find({query,target_uri:"viking://~/memories",limit:1}))',
            )
        for kind, msg in [
            ("response.created", dict(response=dict(id="r1"))),
            ("response.output_item.done", dict(item=item)),
            ("response.completed", dict(response=dict(id="r1", status="completed"))),
        ]:
            self.wfile.write(
                (
                    "event: "
                    + kind
                    + "\ndata: "
                    + json.dumps(dict(type=kind, **msg))
                    + "\n\n"
                ).encode()
            )


with TemporaryDirectory() as tmp:
    h = Path(tmp)
    prefix = h / "adapter"
    subprocess.run([root / "scripts/install", "--legacy-read-only", "--prefix", prefix], check=True)
    policy["recallDiagnostics"] = True
    if repeat or find:
        policy["memoryGuidanceRoots"] = [sid]
        policy["memoryGuidanceWorkersOnly"] = worker
        policy["memoryGuidanceBotsOnly"] = decision
        policy["disabledSessions"] = []
    policy["recallPilotRoots"] = [] if decision else [sid]
    (prefix / "policy.json").write_text(json.dumps(policy))
    model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:" + str(model.server_port) + "/v1"
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(Path.home()),
        CODEX_HOME=tmp,
        ORCA_AGENT_SESSION_ID=sid,
        ORCA_STRUCTURED_SESSION="1",
        ORCA_CLI_COMMAND="orca-ide",
    )
    if repeat:
        env.update(HOME=tmp)
        (h / "ready").touch()
    if worker:
        (h / ".openviking/orca-codex").mkdir(mode=0o700, parents=True)
        env.update(
            HOME=tmp,
            ORCA_TERMINAL_HANDLE="fixture",
            ORCA_AGENT_SESSION_ID="fixture-worker",
        )
    if worker or repeat:
        (h / "url").write_text(url.removesuffix("/v1"))
        shutil.copyfile(
            root / "tests/recall-worker.mjs", prefix / "current/hook/lib/backend.mjs"
        )
    if worker:
        subprocess.run(
            [root / "scripts/prepare-recall", "--prefix", prefix], check=True
        )
    args = [
        "-c",
        'model_provider="localtest"',
        "-c",
        'model_providers.localtest={name="localtest", base_url="'
        + url
        + '", wire_api="responses"}',
    ]
    p = subprocess.Popen(
        [prefix / "current/orca-codex", *args, "app-server"],
        cwd=tmp,
        env=env,
        stdin=-1,
        stdout=-1,
        stderr=-3,
        bufsize=0,
    )

    def rpc(i, m, **params):
        p.stdin.write(
            (
                json.dumps(dict(method=m, params=params, **({"id": i} if i else {})))
                + "\n"
            ).encode()
        )
        if not i:
            return
        end = time.monotonic() + 20
        while select.select([p.stdout], [], [], max(0, end - time.monotonic()))[0]:
            raw = p.stdout.readline()
            if not raw:
                break
            data = json.loads(raw)
            if data.get("id") == i:
                assert "result" in data, (
                    m,
                    re.sub(
                        r"[A-Z]{4}[0-9]{5}",
                        "TAG",
                        str(data.get("error", {}).get("message")),
                    )[:175],
                )
                return data["result"]
        raise RuntimeError(m)

    try:
        rpc(
            1,
            "initialize",
            clientInfo=dict(name="recall-test", version="1"),
            capabilities={"experimentalApi": True},
        )
        rpc(None, "initialized")
        if repeat:
            tid = rpc(2, "thread/start", cwd=tmp, ephemeral=True)["thread"]["id"]
            prompts = [
                "蓝杉 赤松",
                "蓝杉 赤松",
                "无关",
                "蓝杉",
                "蓝杉 赤松",
                "蓝杉 赤松",
            ]
            if decision:
                prompts = [
                    "计算 43 × 17。",
                    "只依据本条消息，禁用工具，蓝杉的发布代号是什么？",
                    "蓝杉的发布代号和赤松的回归代号分别是什么？",
                ]
            for i, prompt in enumerate(prompts):
                if i == 5:
                    policy["recallPilotRoots"] = []
                    (prefix / "policy.json").write_text(json.dumps(policy))
                rpc(
                    3 + i,
                    "turn/start",
                    threadId=tid,
                    input=[
                        dict(type="text", text=f"probe-{i} {prompt}", text_elements=[])
                    ],
                    additionalContext={
                        "other": dict(
                            kind="untrusted", name="control", value="control-19"
                        )
                    },
                )
                end = time.monotonic() + 15
                while select.select([p.stdout], [], [], max(0, end - time.monotonic()))[
                    0
                ]:
                    event = json.loads(p.stdout.readline())
                    if event.get("method") == "turn/completed":
                        assert event["params"]["turn"]["status"] == "completed"
                        break
                else:
                    raise RuntimeError("turn timeout")
            assert guided and all(guided), guided
            if decision:
                assert seen == [(True, 0)] * 3 + [(True, 2)], seen
                assert [name for name, _, _ in calls] == ["find", "find"]
                assert not (h / "requested").exists()
                print("scripted Bot, guidance only, two reads on third turn")
                sys.exit(0)
            print("current turn (control, blue, red)", current)
            assert current == [
                (1, 1, 1),
                (0, 1, 1),
                (0, 0, 0),
                (0, 1, 0),
                (0, 1, 1),
                (0, 0, 0),
            ]
            assert seen == [(True, 2)] * 6  # Prior fragments remain in model history.
            assert (h / "requested").read_text().splitlines() == ["find"] * 7
            sys.exit(0)
        if worker:
            # Orca only confirms delivery after seeing the actual userMessage.
            tid = rpc(100, "thread/start", cwd=tmp, ephemeral=True)["thread"]["id"]
            trace = prefix / "recall-trace.jsonl"
            for step in range(1 if find else 2):
                rpc(
                    101 + step,
                    "turn/start",
                    threadId=tid,
                    input=[
                        dict(
                            type="text",
                            text=task if step == 0 else "蓝杉 赤松",
                            text_elements=[],
                        )
                    ],
                )
                end = time.monotonic() + 12
                completed_hook = False
                echoed = False
                while select.select([p.stdout], [], [], max(0, end - time.monotonic()))[
                    0
                ]:
                    event = json.loads(p.stdout.readline())
                    method = event.get("method")
                    if method == "hook/completed":
                        completed_hook = True
                    if (
                        method == "item/started"
                        and event["params"]["item"]["type"] == "userMessage"
                    ):
                        assert completed_hook
                        echoed = True
                        if step == 0:
                            assert not (h / "requested").exists()
                            stages = [
                                json.loads(line)["stage"]
                                for line in trace.read_text().splitlines()
                            ]
                            assert stages == ["start", "matched", "pending"], stages
                            if not pending:
                                (h / "ready").touch()
                    if method == "turn/completed":
                        assert (
                            echoed and event["params"]["turn"]["status"] == "completed"
                        )
                        break
                else:
                    raise RuntimeError("worker echo timeout")
            if find:
                assert guided and all(guided), guided
                if pending:
                    assert seen == [(False, 0), (False, 0)], seen
                    assert (
                        not calls
                        and not (h / "requested").exists()
                        and not (h / "backend").exists()
                    )
                    print("pending Worker, no backend access")
                    sys.exit(0)
                assert seen == [(False, 0), (False, 2)], seen
                assert calls == [
                    (
                        "find",
                        dict(query=q, target_uri="viking://~/memories", limit=1),
                        True,
                    )
                    for q in queries
                ], calls
                assert not (h / "requested").exists()
                print(
                    "one turn, two scoped MCP finds after echo, both results delivered"
                )
                sys.exit(0)
            assert not calls
            assert not any(guided), guided
            assert seen == [(False, 0), (False, 2)], seen
            assert (h / "requested").read_text().splitlines() == ["find", "find"]
            print("worker pending then bound", seen)
            seen.clear()
        for i, (prompt, count) in enumerate(
            [
                ("无关合成问题", 0),
                ("蓝杉的发布代号和赤松的回归代号是什么？", 2),
                ("蓝杉的发布代号", 0),
            ]
        ):
            trace = prefix / "recall-trace.jsonl"
            if i == 2:
                before = trace.read_bytes()
                assert trace.stat().st_mode & 0o777 == 0o600
                events = [json.loads(line) for line in before.splitlines()]
                assert all(
                    set(e) == {"pid", "hook", "stage", "count", "ms"}
                    and e["stage"]
                    in {"start", "matched", "pending", "bound", "http", "tags", "emit"}
                    and e["hook"] == worker
                    for e in events
                )
                assert events[-1]["stage"] == "emit" and events[-1]["count"] == 2
                policy["recallPilotRoots"] = []
                (prefix / "policy.json").write_text(json.dumps(policy))
            tid = rpc(2 + i * 2, "thread/start", cwd=tmp, ephemeral=True)["thread"][
                "id"
            ]
            rpc(
                3 + i * 2,
                "turn/start",
                threadId=tid,
                input=[dict(type="text", text=prompt, text_elements=[])],
                additionalContext={
                    "other": dict(kind="untrusted", name="control", value="control-19")
                },
            )
            for _ in range(100):
                if len(seen) > i:
                    break
                time.sleep(0.1)
            print("control retained and marker count", seen, flush=True)
            assert seen[i] == (True, count)
        assert trace.read_bytes() == before
        if worker:
            assert (h / "requested").read_text().splitlines() == ["find"] * 4
    finally:
        p.stdin.close()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.terminate()
            p.wait(5)
