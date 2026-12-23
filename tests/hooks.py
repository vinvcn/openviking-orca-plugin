"""Run only inside a disposable installation with simulated identity and backend."""

import shlex

exec(open("overlay-worker.py").read().split("for host in sys.argv")[0])
assert (root / "hook/lib/backend.mjs").read_text().startswith("// P3 test adapter")
assert "codex" in sys.argv or "omp" in sys.argv
native = (root / "IDENTITY_ONLY").is_file()
model_requests = []
injected = []
pending_first = "--worker-pending" in sys.argv
ready_echo = threading.Event()


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if pending_first:
            assert ready_echo.wait(8), "no Orca-style userMessage confirmation"
        model_requests.append(self.path)
        injected.append(b"P3-qa-bot" in data)
        if self.path.endswith("/compact"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                b'{"output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":"summary"}]}]}'
            )
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if self.path.endswith("chat/completions"):
            for delta, reason in [
                ({"role": "assistant", "content": "OK"}, None),
                ({}, "stop"),
            ]:
                obj = dict(
                    id="local",
                    object="chat.completion.chunk",
                    created=123,
                    model="fixture",
                    choices=[dict(index=0, delta=delta, finish_reason=reason)],
                )
                self.wfile.write(("data: " + json.dumps(obj) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")
            return
        for kind, msg in [
            ("response.created", dict(response=dict(id="r1"))),
            (
                "response.output_item.done",
                dict(
                    item=dict(
                        type="message",
                        id="m1",
                        role="assistant",
                        content=[dict(type="output_text", text="OK")],
                    )
                ),
            ),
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


model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=model.serve_forever, daemon=True).start()
url = "http://127.0.0.1:" + str(model.server_port) + "/v1"


def verify_activity():
    recall = "--recall" in sys.argv
    assert any(injected) == recall, (injected, calls)
    assert all(u == "qa-bot" and a == "orca" for _, u, a, _ in calls)
    if native:
        assert any(m.endswith("/messages/batch") for m, *_ in calls), calls
        return
    assert all("/sessions" not in m and "commit" not in m for m, *_ in calls)
    if not recall and "--capture" not in sys.argv:
        assert not calls
    if "--capture" in sys.argv:
        attempts = (
            (h / "attempts").read_text().splitlines()
            if (h / "attempts").exists()
            else []
        )
        print("Capture attempts before policy check", attempts, flush=True)
        assert "/api/v1/sessions/ID/messages/batch" in attempts


def events():
    return (h / "events").read_text().splitlines() if (h / "events").exists() else []


if "codex" in sys.argv:
    worker_end = "--worker-end" in sys.argv or pending_first
    h, env = config(
        "codex-events",
        worker if worker_end else qa,
        fixture("pending" if pending_first else "dispatched"),
    )
    if worker_end:
        env["ORCA_TERMINAL_HANDLE"] = "synthetic"
        policies = []

        def patch_policy(handler):
            body = json.loads(
                handler.rfile.read(int(handler.headers["Content-Length"]))
            )
            policies.append((handler.path, body["auto_commit_policy"]))
            handler.send_response(200)
            handler.send_header("Content-Type", "application/json")
            handler.end_headers()
            handler.wfile.write(b'{"status":"ok","result":{}}')

        Mock.do_PATCH = patch_policy
    adapter = root / "hook/scripts/hook.mjs"
    if worker_end and "end-returned" not in adapter.read_text():
        # Signal that the real hook returned after its identity check.
        adapter.write_text(
            adapter.read_text()
            + """
if (process.argv[2] === "SessionEnd")
  (await import("node:fs")).writeFileSync(process.env.HOME + "/end-returned", "1");
"""
        )
    (h / "tap.py").write_text("""import json,subprocess,sys,os
raw=sys.stdin.buffer.read()
result=subprocess.run(['node',*sys.argv[1:]],input=raw,stdout=-1,timeout=10)
with open(os.path.join(os.environ['HOME'],'events'),'a') as log:
 print(sys.argv[2],json.loads(raw).get('source','-'),result.returncode,file=log)
sys.stdout.buffer.write(result.stdout)
""")
    template = json.loads((root / "hook/hosts/codex/hooks.json").read_text())["hooks"]
    hooks = {}
    for key, groups in template.items():
        hook = groups[0]["hooks"][0]
        if "/scripts/hook.mjs" not in hook["command"]:
            continue
        hook["command"] = shlex.join(
            [sys.executable, str(h / "tap.py"), str(adapter), key, "codex"]
        )
        hooks[key] = groups[:1]
    if not native:
        (h / "hooks.json").write_text(json.dumps(dict(hooks=hooks)))
    args = [
        "-c",
        'model_provider="localtest"',
        "-c",
        'model_providers.localtest={name="localtest", base_url="'
        + url
        + '", wire_api="responses"}',
    ]

    def start():
        global p
        p = launch([str(root / "orca-codex"), *args, "app-server"])
        rpc(
            1,
            "initialize",
            dict(
                clientInfo=dict(name="p18", version="1.0"),
                capabilities={"experimentalApi": True},
            ),
        )
        rpc(None, "initialized", {})

    def listing():
        return rpc(2, "hooks/list", dict(cwds=[str(h)]))["data"][0]["hooks"]

    if not native:
        start()
        try:
            entries = listing()
            print(
                "Hook inventory",
                [(e["eventName"], e["trustStatus"]) for e in entries],
                flush=True,
            )
            assert entries and {e["command"] for e in entries} == {
                v[0]["hooks"][0]["command"] for v in hooks.values()
            }
            trust = {e["key"]: dict(trusted_hash=e["currentHash"]) for e in entries}
            rpc(
                3,
                "config/batchWrite",
                dict(
                    edits=[
                        dict(keyPath="hooks.state", value=trust, mergeStrategy="upsert")
                    ],
                    reloadUserConfig=True,
                ),
            )
        finally:
            stop()
    start()
    try:
        assert len(listing()) == (7 if native else len(hooks)) and all(
            e["trustStatus"] == "trusted" for e in listing()
        )
        tid = rpc(4, "thread/start", dict(cwd=str(h), ephemeral=False))["thread"]["id"]
        rpc(
            5,
            "turn/start",
            dict(
                threadId=tid,
                input=[
                    dict(
                        type="text",
                        text="What was our earlier synthetic project decision about release QA?",
                        text_elements=[],
                    )
                ],
            ),
        )
        if "--end-only" in sys.argv or worker_end:
            assert native
            deadline = time.monotonic() + 25
            while select.select(
                [p.stdout], [], [], max(0, deadline - time.monotonic())
            )[0]:
                event = json.loads(p.stdout.readline())
                if (
                    pending_first
                    and event.get("method") == "item/started"
                    and event["params"]["item"]["type"] == "userMessage"
                ):
                    # Orca confirms dispatch only after the first user message echo.
                    assert any("/search/" in path for path, *_ in calls), calls
                    assert not policies and not any(
                        "/sessions/" in path for path, *_ in calls
                    )
                    change(fixture())
                    ready_echo.set()
                if event.get("method") == "turn/completed":
                    assert event["params"]["turn"]["status"] == "completed"
                    break
            else:
                raise TimeoutError("turn")
            if pending_first:
                assert ready_echo.is_set() and injected == [True]
                print(
                    "Pending first prompt: recall before delivery confirmation",
                    flush=True,
                )
            session = f"/api/v1/sessions/cx-{tid}"

            def count(path):
                return sum(m == session + path for m, *_ in calls)

            def wait_for(path):
                deadline = time.monotonic() + 12
                while not count(path):
                    assert time.monotonic() < deadline, (path, calls)
                    time.sleep(0.05)

            # Exercise the first shutdown without compact, resume or a second turn.
            if worker_end:
                # Revoke immediately at turn completion, before SessionEnd.
                (h / "fixture").write_text(json.dumps(dict(fixture(), workers=[])))
                print(
                    "at completion: batches, policies",
                    count("/messages/batch"),
                    len(policies),
                    flush=True,
                )
                assert count("/messages/batch") == 1
                assert len(policies) == 1 and policies[0][0] == session + "/config"
                assert policies[0][1]["idle_timeout_seconds"] == 1800
            else:
                wait_for("/messages/batch")
            result = rpc(7, "thread/unsubscribe", dict(threadId=tid))
            assert result["status"] == "unsubscribed"
            p.stdin.close()
            assert p.wait(timeout=10) == 0
            # SessionEnd can finish in a detached process after Codex exits.
            if worker_end:
                deadline = time.monotonic() + 5
                while not (h / "end-returned").exists():
                    assert time.monotonic() < deadline, "SessionEnd did not return"
                    time.sleep(0.05)
                assert len(policies) == 1
                verify_activity()
                assert count("/messages/batch") == 1 and count("/commit") == 0
                print("Worker revoked: no late writes; idle policy already persisted")
                sys.exit(0)
            wait_for("/commit")
            verify_activity()
            assert count("/messages/batch") == count("/commit") == 1
            print("Codex first shutdown: one batch and one commit", flush=True)
            sys.exit(0)
        time.sleep(3)
        print("turn", events(), model_requests, flush=True)
        rpc(6, "thread/compact/start", dict(threadId=tid))
        time.sleep(3)
        rpc(7, "thread/unsubscribe", dict(threadId=tid))
    finally:
        stop()
    print("closed", events(), model_requests, flush=True)
    start()
    try:
        rpc(8, "thread/resume", dict(threadId=tid, cwd=str(h)))
        rpc(
            9,
            "turn/start",
            dict(
                threadId=tid,
                input=[
                    dict(
                        type="text",
                        text="Do you recall the earlier synthetic QA release plan?",
                        text_elements=[],
                    )
                ],
            ),
        )
        time.sleep(3)
    finally:
        stop()
    print("resume", events(), flush=True)
    print(
        "Codex injected",
        injected,
        "endpoints",
        [m.split("?")[0] for m, *_ in calls],
        flush=True,
    )
    if not native:
        assert {
            "SessionStart startup 0",
            "SessionStart resume 0",
            "Stop - 0",
            "PreCompact - 0",
            "UserPromptSubmit - 0",
            "SessionEnd - 0",
        } <= set(events())
        assert all(event.endswith(" 0") for event in events())
    verify_activity()
if "omp" in sys.argv:
    model_requests.clear()
    injected.clear()
    calls.clear()
    h, env = config("omp-events", qa, fixture())
    agent = h / ".omp/agent"
    agent.mkdir(parents=True)
    (agent / "models.yml").write_text(
        json.dumps(
            dict(
                providers=dict(
                    localtest=dict(
                        baseUrl=url,
                        api="openai-completions",
                        apiKey="synthetic",
                        models=[
                            dict(
                                id="fixture",
                                name="fixture",
                                contextWindow=64000,
                                maxTokens=4000,
                            )
                        ],
                    )
                )
            )
        )
    )
    (agent / "config.yml").write_text(
        "modelRoles:\n  default: localtest/fixture\ncompaction:\n  keepRecentTokens: 256\n  autoContinue: false\n"
    )
    p = launch([str(root / "orca-omp"), "acp"])
    try:
        rpc(1, "initialize", dict(protocolVersion=1, clientCapabilities={}))
        session = rpc(2, "session/new", dict(cwd=str(h), mcpServers=[]))
        print("ACP session", list(session), events(), flush=True)

        rpc(
            4,
            "session/prompt",
            dict(
                sessionId=session["sessionId"],
                prompt=[dict(type="text", text="Synthetic QA background. " * 3600)],
            ),
        )
        assert (
            rpc(
                3,
                "session/prompt",
                dict(
                    sessionId=session["sessionId"],
                    prompt=[
                        dict(
                            type="text",
                            text="What was our earlier synthetic project decision about release QA?",
                        )
                    ],
                ),
            )["stopReason"]
            == "end_turn"
        )
        for _ in range(100):
            if any(x.startswith("compact ") for x in events()):
                break
            time.sleep(0.1)
    finally:
        stop()
        print("OMP events", events(), "injected requests", sum(injected), flush=True)
    assert {
        n + " ok"
        for n in [
            "session_start",
            "before_agent_start",
            "context",
            "turn_end",
            "agent_end",
            "session_shutdown",
        ]
    } <= set(events())
    assert {
        "session_before_compact ok",
        "session_compact ok",
        "compact complete",
    } <= set(events())
    assert not any(e.endswith("failed") for e in events())
    verify_activity()
print("OpenViking requests", [m for m, *_ in calls], flush=True)
