"""One dispatch per temporary release. The native launcher repeats identity checks."""

import json
import os
import time
from pathlib import Path


def claim(plan, policy, root, directory, deadline):
    if (
        time.time() >= deadline
        or policy.get("enabled") is not True
        or root not in policy["allowedRootSessions"]
        or root in policy["disabledSessions"]
        or plan.get("root") != root
        or plan.get("user") != "qa-bot"
        or plan.get("role") != "worker"
        or plan.get("state") not in ("pending", "bound")
        or not plan.get("dispatch")
    ):
        return False
    try:
        with (directory / "claim.json").open("x") as receipt:
            json.dump(plan, receipt)
    except FileExistsError:
        return False
    return True


def route(agent, args, plan, policy, directory):
    config = directory / "trial.json"
    if agent != "codex" or not config.is_file() or args[-1:] != ["app-server"]:
        return
    trial = json.loads(config.read_text())
    target = Path(trial["target"])
    if target.is_file() and claim(
        plan, policy, trial["root"], directory, trial["expires"]
    ):
        os.execv(target, [str(target), *args])
