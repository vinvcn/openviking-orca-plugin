"""Exercise the app-server protocol without network or actual memory."""

from pathlib import Path
import json, runpy, subprocess
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
adapter = runpy.run_path(str(root / "launcher/legacy_recall.py"))
relay = adapter["RecallTurns"]()
key = relay.key


def turn(text, tid="a", **extra):
    return (
        json.dumps(
            dict(
                id=3,
                method="turn/start",
                params=dict(
                    threadId=tid, input=[dict(type="text", text=text)], **extra
                ),
            )
        ).encode()
        + b"\n"
    )


def apply(raw):
    return json.loads(relay.apply(raw))["params"]


control = {"client": dict(kind="untrusted", name="other", value="control")}
with patch("subprocess.run") as run:
    run.return_value.stdout = b"synthetic"
    raw = turn("unrelated", additionalContext=control)
    assert relay.apply(raw) == raw
    run.assert_not_called()
    params = apply(turn("secret fixture 蓝杉"))
    assert params["input"][0]["text"] == "secret fixture 蓝杉"
    value = params["additionalContext"][key]["value"]
    assert value.startswith("本轮检索时间 ") and value.endswith("\nsynthetic")
    assert params["additionalContext"] == {
        **control,
        key: dict(kind="untrusted", name="openviking", value=value),
    }
    assert run.call_args.args[0][2:] == ["蓝杉"]
    assert "secret fixture" not in str(run.call_args)
    raw = turn("next", "b")
    assert relay.apply(raw) == raw
    assert apply(turn("next"))["additionalContext"] == control
    apply(turn("赤松"))
    run.side_effect = subprocess.TimeoutExpired("node", 4)
    assert apply(turn("赤松"))["additionalContext"] == control
    assert relay.apply(turn("蓝杉")) == turn("蓝杉")
    collision = turn("蓝杉", additionalContext={key: control["client"]})
    assert relay.apply(collision) == collision
    assert relay.apply(b"not-json") == b"not-json"
print("Recall context isolation, timeout and cleanup passed")
