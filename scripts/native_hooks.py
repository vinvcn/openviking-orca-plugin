"""Resolve release-specific Codex hook settings without editing either Codex home."""

import json, os, select, shlex, shutil, subprocess, tempfile, time


def prepare(release):
    hooks = release / "hook"
    template = json.loads((hooks / "hosts/codex/hooks.json").read_text())["hooks"]
    commands = set()
    settings = []
    for event, groups in template.items():
        for group in groups:
            for item in group["hooks"]:
                cmd = shlex.split(item["command"])
                if cmd[0] != "node" or not cmd[1].startswith("${PLUGIN_ROOT}/"):
                    raise ValueError("Unexpected upstream hook handler")
                path = hooks / cmd[1].split("/", 1)[1]
                if (
                    not path.resolve().is_relative_to(hooks.resolve())
                    or not path.is_file()
                ):
                    raise ValueError("Unexpected hook path")
                item["command"] = shlex.join(
                    [shutil.which("node"), str(path), *cmd[2:]]
                )
                commands.add(item["command"])
        settings.extend(["-c", "hooks." + event + "=" + toml(groups)])
    entries = check(settings, commands)
    trust = {e["key"]: {"trusted_hash": e["currentHash"]} for e in entries}
    settings.extend(["-c", "hooks.state=" + toml(trust)])
    if any(e["trustStatus"] != "trusted" for e in check(settings, commands)):
        raise ValueError("Unconfirmed release hooks")
    (release / "native-hooks.json").write_text(json.dumps(settings))


def toml(v):
    if isinstance(v, dict):
        return "{" + ",".join(json.dumps(k) + "=" + toml(x) for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ",".join(map(toml, v)) + "]"
    return json.dumps(v, ensure_ascii=False)


def check(args, commands):
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(HOME=tmp, CODEX_HOME=tmp, PATH=os.environ["PATH"])
        with subprocess.Popen(
            ["codex", *args, "app-server"],
            cwd=tmp,
            env=env,
            stdin=-1,
            stdout=-1,
            stderr=-3,
            bufsize=0,
        ) as p:
            try:
                for i, m, v in [
                    (
                        1,
                        "initialize",
                        dict(
                            clientInfo=dict(name="orca-native", version="1"),
                            capabilities={"experimentalApi": True},
                        ),
                    ),
                    (None, "initialized", {}),
                    (2, "hooks/list", dict(cwds=[tmp])),
                ]:
                    p.stdin.write(
                        (
                            json.dumps(
                                dict(method=m, params=v, **({"id": i} if i else {}))
                            )
                            + "\n"
                        ).encode()
                    )
                    if not i:
                        continue
                    until = time.monotonic() + 10
                    while select.select(
                        [p.stdout], [], [], max(0, until - time.monotonic())
                    )[0]:
                        raw = p.stdout.readline()
                        if not raw:
                            raise RuntimeError("Codex exited")
                        reply = json.loads(raw)
                        if reply.get("id") == i:
                            break
                    else:
                        raise RuntimeError("hooks/list timeout")
                hooks = reply["result"]["data"][0]["hooks"]
                entries = [h for h in hooks if h["source"] == "sessionFlags"]
                if {e["command"] for e in entries} != commands:
                    raise ValueError("Incomplete Codex hook inventory")
                return entries
            finally:
                p.stdin.close()
                try:
                    p.wait(3)
                except subprocess.TimeoutExpired:
                    p.kill()
