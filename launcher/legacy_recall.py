"""Synthetic recall used only by the legacy read-only pilot."""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent


def recall_projects(projects):
    try:
        proc = subprocess.run(
            ["node", str(ROOT / "recall.mjs"), *projects],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=4,
            check=True,
        )
        return proc.stdout.decode("utf-8").strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


class RecallTurns:
    """Preserve client fragments and remove the previous pilot fragment next turn."""

    key = "orca-openviking-qa-pilot"

    def __init__(self):
        self.context = {}
        self.active = set()

    def apply(self, line):
        try:
            request = json.loads(line)
            if request.get("method") != "turn/start":
                return line
            params = request["params"]
            tid = params["threadId"]
            if not isinstance(tid, str) or not tid:
                return line
            supplied = params.get("additionalContext")
            if supplied is not None:
                if not isinstance(supplied, dict):
                    return line
                self.context[tid] = supplied
            original = self.context.get(tid, {})
            if self.key in original:
                self.active.discard(tid)
                return line
            texts = [
                x.get("text", "")
                for x in params.get("input", [])
                if isinstance(x, dict) and x.get("type") == "text"
            ]
            projects = [
                name
                for name in ("蓝杉", "赤松")
                if any(name in v for v in texts if isinstance(v, str))
            ]
            memory = recall_projects(projects) if projects else ""
            if not memory and tid not in self.active:
                return line
            fragments = dict(original)
            if memory:
                # Codex suppresses unchanged fragments across consecutive turns.
                stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                fragments[self.key] = dict(
                    kind="untrusted",
                    name="openviking",
                    value=f"本轮检索时间 {stamp}\n{memory}",
                )
                self.active.add(tid)
            else:
                self.active.discard(tid)
            params["additionalContext"] = fragments
            return json.dumps(request, separators=(",", ":")).encode() + b"\n"
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            return line
