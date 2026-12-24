"""Native routing for all supported Bots and their direct Workers."""

exec(open("overlay-worker.py").read().split("for host in sys.argv")[0])
policy = root.parents[1] / "policy.json"
original = policy.read_text()
extra = {"代码 Bot": "code-bot", "运维 Bot": "ops-bot"}
parents = {
    dev: "fullstack-bot",
    qa: "qa-bot",
    **{str(uuid.uuid4()): u for u in extra.values()},
}
try:
    policy.write_text(
        json.dumps(
            dict(
                json.loads(original),
                isolatedAgentHomes=True,
                filterCodexThreadMcp=True,
                preserveCodexHistorySessions=list(parents),
                bots={**json.loads(original)["bots"], **extra},
            )
        )
    )
    for parent, user in parents.items():
        for child in (False, True):
            f = fixture("pending" if child else "dispatched")
            f["mapping"].update(extra)
            for name, owner in extra.items():
                f["chats"][name] = [
                    dict(id=k, closed=False) for k, v in parents.items() if v == owner
                ]
            f["dispatch"]["creator_orca_session_id"] = parent
            h, env = config(user + str(child), worker if child else parent, f)
            if child:
                env["ORCA_TERMINAL_HANDLE"] = "fixture"
            else:
                (h / "config.toml").write_text(
                    '[mcp_servers.orca_openviking]\ncommand="touch"\nargs=['
                    + json.dumps(str(h / "legacy"))
                    + "]\n"
                )
            p = launch([str(root / "orca-codex"), "app-server"])
            try:
                rpc(
                    1,
                    "initialize",
                    dict(
                        clientInfo=dict(name="filter", version="1"),
                        capabilities={"experimentalApi": True},
                    ),
                )
                rpc(None, "initialized", {})
                settings = {
                    "mcp_servers.openviking-test.command": "touch",
                    "mcp_servers.openviking-test.args": [str(h / "legacy")],
                }
                tid = rpc(
                    2, "thread/start", dict(cwd=str(h), ephemeral=True, config=settings)
                )["thread"]["id"]
                servers = rpc(3, "mcpServerStatus/list", dict(threadId=tid))["data"]
                assert [
                    s["name"] for s in servers if "viking" in s["name"] and s["tools"]
                ] == ["openviking-memory"]
                assert not (h / "legacy").exists()
                assert any(m == "tools/list" and u == user for m, u, *_ in calls)
                print("single native server", user, "worker" if child else "bot")
            finally:
                stop()
                calls.clear()
finally:
    policy.write_text(original)
