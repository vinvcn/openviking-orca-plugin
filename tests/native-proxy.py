"""Client contract against a disposable MCP service, with no real identities."""

exec(open("overlay-worker.py").read().split("for host in sys.argv")[0])
expected.extend(["remember", "forget", "add_skill", "unexpected_future_tool"])


def init():
    rpc(
        1,
        "initialize",
        dict(
            protocolVersion="2025-03-26",
            clientInfo=dict(name="probe", version="1"),
            capabilities={},
        ),
    )
    rpc(None, "notifications/initialized", {})
    return sorted(t["name"] for t in rpc(2, "tools/list", {})["tools"])


def invoke(i, name, err=False):
    return rpc(
        i, "tools/call", dict(name=name, arguments=dict(query="fixture")), err=err
    )


for is_worker in [False, True]:
    f = fixture("pending" if is_worker else "dispatched")
    h, env = config("native-" + str(is_worker), worker if is_worker else qa, f)
    env.update(
        OV_ORCA_ROOT=qa if is_worker else "",
        OV_ORCA_USER="qa-bot",
        OV_ORCA_DISPATCH="d" if is_worker else "",
    )
    p = launch(proxy)
    try:
        assert init() == sorted(expected + ["write"])
        if is_worker:
            assert "RESULT-qa-bot" in str(invoke(3, "find"))
            assert [name for method, _, _, name in calls if method == "tools/call"] == [
                "find"
            ]
            calls.clear()
            change(fixture())
        for i, name in enumerate(
            ["write", "remember", "forget", "add_skill", "unexpected_future_tool"], 4
        ):
            assert "RESULT-qa-bot" in str(invoke(i, name))
        assert [n for m, _, _, n in calls if m == "tools/call"] == [
            "write",
            "remember",
            "forget",
            "add_skill",
            "unexpected_future_tool",
        ]
        calls.clear()
        f["disabled"] = [qa]
        change(f)
        invoke(10, "write", True)
        assert not calls
    finally:
        stop()
print("Native discovery, pending Worker, dynamic tools and revocation passed")

# Even a valid dispatch for the same QA identity cannot replace the launch parent.
for label, parent in [("wrong", dev), ("missing", "")]:
    h, env = config("native-root-" + label, worker, fixture("pending"))
    env.update(OV_ORCA_ROOT=parent, OV_ORCA_USER="qa-bot", OV_ORCA_DISPATCH="d")
    result = run(
        [
            "node",
            "--input-type=module",
            "-e",
            f"import {{ access }} from {json.dumps((root / 'hook/lib/binding.mjs').as_uri())};console.log(await access())",
        ]
    )
    assert result.strip() == "off"
print("Unmatched and missing launch parent denied")
