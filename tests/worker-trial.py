"""Exercise opt-in one-shot routing with synthetic plans only."""

import runpy
import tempfile
from pathlib import Path

claim = runpy.run_path(
    Path(__file__).resolve().parents[1] / "scripts/worker_trial.py"
)["claim"]
plan = {
    "role": "worker",
    "root": "qa",
    "dispatch": "d",
    "state": "pending",
    "user": "qa-bot",
}
policy = {"enabled": True, "allowedRootSessions": ["qa"], "disabledSessions": []}
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    for change in (
        {"role": "bot"},
        {"root": "other"},
        {"state": "off"},
        {"user": "fullstack-bot"},
        {"dispatch": ""},
    ):
        assert not claim(plan | change, policy, "qa", folder, 1e12)
    for change in (
        {"enabled": False},
        {"disabledSessions": ["qa"]},
        {"allowedRootSessions": []},
    ):
        assert not claim(plan, policy | change, "qa", folder, 1e12)
    assert not claim(plan, policy, "qa", folder, 0)
    assert claim(plan, policy, "qa", folder, 1e12)
    assert not claim(plan | {"dispatch": "second"}, policy, "qa", folder, 1e12)
    with tempfile.TemporaryDirectory() as fresh:
        assert claim(plan | {"state": "bound"}, policy, "qa", Path(fresh), 1e12)
print("One-shot routing and exclusions passed")
