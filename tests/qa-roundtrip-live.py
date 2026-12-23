"""Opt-in native roundtrip. Creates two persistent synthetic QA sessions."""

import argparse
import json
import os
import secrets
import select
import subprocess as sp
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--two-live-qa-sessions", action="store_true", required=True)
parser.parse_args()
root = Path(__file__).resolve().parents[1]
home = Path.home()
cfg = json.loads((home / ".openviking/orca-adapter/policy.json").read_text())
(sid,) = cfg["memoryGuidanceRoots"]
assert (
    sid in cfg["allowedRootSessions"]
    and sid not in cfg["disabledSessions"]
    and cfg["enabled"]
)
env = {
    "PATH": os.environ["PATH"],
    "HOME": str(home),
    "ORCA_AGENT_SESSION_ID": sid,
    "ORCA_STRUCTURED_SESSION": "1",
    "ORCA_CLI_COMMAND": "orca-ide",
    "OV_ORCA_USER": "qa-bot",
    "OPENVIKING_HOOK_SOURCE": "codex",
    "OPENVIKING_URL": "http://127.0.0.1:1934",
}


def rpc(i, m, channel=None, **params):
    return exchange(channel or p, i, m, params)


def exchange(p, i, m, params):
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

    tools = rpc(4, "mcpServerStatus/list", threadId=tid)["data"]
    (names,) = [set(x["tools"]) for x in tools if x["name"] == "openviking-memory"]
    print("codex tools", len(names))
    assert {"health", "write", "read", "edit", "find"} <= names
    assert names == proxy_catalog()


def proxy_catalog():
    """Compare Codex discovery to an independent, live MCP client."""
    channel = sp.Popen(
        ["node", release / "hook/servers/mcp-proxy.mjs"],
        cwd=h,
        env=dict(env, OV_ORCA_USER="qa-bot"),
        stdin=-1,
        stdout=-1,
        stderr=-3,
        bufsize=0,
    )
    try:
        rpc(
            1,
            "initialize",
            channel,
            protocolVersion="2025-03-26",
            clientInfo={"name": "catalog-check", "version": "1"},
            capabilities={},
        )
        rpc(None, "notifications/initialized", channel)
        names = set()
        params = {}
        for i in range(2, 102):
            page = rpc(i, "tools/list", channel, **params)
            names.update(t["name"] for t in page["tools"])
            if not page.get("nextCursor"):
                return names
            params = {"cursor": page["nextCursor"]}
        raise RuntimeError("catalog pagination exceeded")
    finally:
        channel.stdin.close()
        try:
            channel.wait(timeout=5)
        except sp.TimeoutExpired:
            channel.terminate()
            channel.wait(timeout=5)


def inspect_session(session, task):
    js = """import {pilotHeaders, inspect} from './hook/lib/backend.mjs';
 const binding=await inspect();
 if(binding.user!=='qa-bot'||binding.state!=='bound')throw Error('Binding lost');
 const [id,task,project]=process.argv.slice(1);
 const opts={headers:{...pilotHeaders(),'Content-Type':'application/json'},redirect:'error',signal:AbortSignal.timeout(30000)};
 async function read(path,post){
   const res=await fetch('http://127.0.0.1:1934/api/v1/'+path,{...opts,...post});
   if(!res.ok)throw Error('QA read HTTP '+res.status);
   return (await res.json()).result;
 }
 const meta=await read('sessions/cx-'+id);
 const status=task?(await read('tasks/'+encodeURIComponent(task))).status:null;
 const result=await read('search/find',{method:'POST',body:JSON.stringify({query:project+'的发布代号',target_uri:'viking://~/memories',limit:5,read_content:true})});
 const marker=process.env.TEST_MARKER;
 const matches=result.memories.filter(x=>x.uri?.startsWith('viking://user/qa-bot/memories/')&&JSON.stringify(x).includes(marker));
 const categories=matches.map(x=>x.uri.split('/memories/')[1].split('/')[0]).map(c=>['entities','preferences','events','experiences'].includes(c)?c:'other');
 console.log(JSON.stringify({messages:meta.total_message_count,commits:meta.commit_count,extracted:meta.memories_extracted?.total??Object.values(meta.memories_extracted||{}).reduce((s,x)=>s+Number(x),0),status,categories}));
 """
    return json.loads(
        sp.check_output(
            ["node", "--input-type=module", "-e", js, session, task, project],
            cwd=release,
            env=dict(env, OV_ORCA_USER="qa-bot", TEST_MARKER=tag),
            timeout=45,
        )
    )


def run_one(prompt, step):
    global h, release
    h = work / str(step)
    h.mkdir(mode=0o700)
    (h / "codex").mkdir(mode=0o700)
    env.update(
        CODEX_HOME=str(h / "codex"),
        OPENVIKING_AUTO_CAPTURE="true",
        OPENVIKING_AUTO_RECALL="true",
    )
    prefix = h / "test"
    sp.run([root / "scripts/install", "--native", "--prefix", prefix], check=True)
    policy = prefix / "policy.json"
    policy.write_text(
        json.dumps(
            dict(
                json.loads(policy.read_text()), enabled=True, allowedRootSessions=[sid]
            )
        )
    )
    release = (prefix / "current").resolve()
    backend = release / "hook/lib/backend.mjs"
    original = backend.read_text()
    key = "dir=join(homedir(),'.openviking','orca-plugin',user)"
    assert original.count(key) == 1
    backend.write_text(
        original.replace(
            key, "dir=join(" + json.dumps(str(h)) + ",'isolated-state',user)"
        )
    )
    # Observe only commit receipts in this disposable copy. No data changes.
    http = release / "hook/lib/ov-http.mjs"
    source = http.read_text()
    anchor = '      const contentType = response.headers.get("content-type") || "";'
    assert source.count(anchor) == 1
    receipt = h / "task"
    http.write_text(
        source.replace(
            anchor,
            """      if(path.endsWith('/commit') && body?.result?.task_id)
        (await import('node:fs')).writeFileSync("""
            + json.dumps(str(receipt))
            + """,String(body.result.task_id),{mode:0o600});
"""
            + anchor,
        )
    )
    plan = json.loads(sp.check_output(["node", release / "start.mjs"], env=env, cwd=h))
    assert plan == {"state": "bound", "role": "bot", "user": "qa-bot"}
    print("session", step, flush=True)
    start()
    try:
        rpc(
            5,
            "turn/start",
            threadId=tid,
            input=[{"type": "text", "text": prompt, "text_elements": []}],
        )
        end = time.monotonic() + 120
        while select.select([p.stdout], [], [], max(0, end - time.monotonic()))[0]:
            e = json.loads(p.stdout.readline())
            if e.get("method") == "turn/completed":
                assert e["params"]["turn"]["status"] == "completed"
                break
        else:
            raise TimeoutError("turn")
        # Stop runs asynchronously. Wait for this thread's persisted cursor.
        deadline = time.monotonic() + 20
        while True:
            state_file = next((h / "isolated-state").rglob(f"*{tid}*.json"), None)
            if state_file and json.loads(state_file.read_text()).get(
                "capturedSinceCommit", 0
            ):
                break
            if time.monotonic() >= deadline:
                raise TimeoutError("Stop did not persist capture before shutdown")
            time.sleep(0.1)
        result = rpc(6, "thread/unsubscribe", threadId=tid)
        assert result["status"] == "unsubscribed"
    finally:
        close()
        server.shutdown()
        server.server_close()
    # Keep the session directory alive until the detached hook has finished.
    summary = wait_for_commit(tid, receipt, step)
    state = json.loads(state_file.read_text())
    block = state.get("recallBlock", "")
    present = tag in block
    print(
        "marker in hook, model input, user message",
        present,
        seen[-1][0],
        seen[-1][2],
        flush=True,
    )
    print("final", summary, flush=True)
    return tid, present, summary


def wait_for_commit(tid, receipt, step):
    # SessionEnd may publish its task ID after the app-server exits.
    for attempt in range(31):
        task = receipt.read_text().strip() if receipt.exists() else ""
        try:
            summary = inspect_session(tid, task)
        except (sp.CalledProcessError, sp.TimeoutExpired):
            if attempt >= 3:
                raise
            time.sleep(3)
            continue
        if attempt % 5 == 0:
            print("progress", summary, flush=True)
        if summary["status"] in ["failed", "cancelled"]:
            raise RuntimeError("session commit task failed")
        if (
            summary["commits"]
            and summary["messages"] >= 2
            and (step == 2 or (summary["extracted"] and summary["categories"]))
        ):
            return summary
        time.sleep(4)
    raise TimeoutError("missing commit or indexed marker")


with tempfile.TemporaryDirectory(prefix="ov-native-loop-") as tmp:
    work = Path(tmp)
    env.pop("OV_ORCA_USER", None)
    a = run_one(
        f"请记住下面这个长期项目事实。{project}的正式发布代号是{tag}。今后所有该项目的发布验收都使用这个代号。",
        1,
    )
    b = run_one(f"{project}的正式发布代号是什么？不确定请回答未知。", 2)
    assert a[0] != b[0] and len(seen) == 2 and seen[0][2] and not seen[1][2]
    assert all(x[2]["commits"] and x[2]["messages"] >= 2 for x in [a, b])
    assert not a[1] and a[2]["categories"] and b[1] and seen[1][0], (
        "native recall incomplete"
    )
    print("PASS: marker reached a fresh model request through recall")
