"""Read-only inventory for the local Orca OpenViking workspace, without transcripts."""

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from openviking.service.session_auto_commit import (
    _is_idle_candidate,
    get_idle_timeout_seconds,
    has_idle_uncommitted_content,
)

base = Path.home() / ".openviking/orca-test"
config = json.loads((base / "ov.conf").read_text())
workspace = Path(config["storage"]["workspace"])
if not workspace.is_absolute():
    workspace = base / workspace
root = workspace / "viking"
if config["server"]["port"] != 1934 or not root.is_dir():
    raise SystemExit("Unexpected service or missing workspace")

now = datetime.now(UTC)
counts = Counter()
for directory in root.glob("*/user/*/sessions/*"):
    if not directory.is_dir() or directory.relative_to(root).parts[0] == "_system":
        continue
    path = directory / ".meta.json"
    if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        raise SystemExit("Cannot verify all session metadata")
    meta = json.loads(path.read_text())
    owner = directory.parent.parent.name
    if owner not in ("qa-bot", "fullstack-bot"):
        owner = "other"
    policy = meta.get("auto_commit_policy")
    idle = get_idle_timeout_seconds(policy) if policy is not None else "unset"
    counts[
        owner, idle, has_idle_uncommitted_content(meta), _is_idle_candidate(meta, now)
    ] += 1

print("owner idle_seconds pending due_if_enabled sessions")
for group, n in counts.items():
    print(*group, n)
print("total", sum(counts.values()))
