"""Install an immutable user-local copy and two user timers."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.umask(0o077)
src = Path(__file__).resolve().parents[1]
base = Path.home() / ".openviking/orca-monitoring"
units = Path.home() / ".config/systemd/user"
server = src.parent / ".openviking-venv/bin/openviking-server"
if not server.is_file():
    raise SystemExit("Missing OpenViking virtual environment")
paths = [str(Path(sys.executable).parent)]
for name in ("node", "codex", "omp", "patch"):
    paths.append(str(Path(shutil.which(name) or sys.exit("Missing " + name)).parent))
paths.extend(["/usr/local/bin", "/usr/bin", "/bin"])
base.mkdir(mode=0o700, exist_ok=True)
if (
    base.is_symlink()
    or base.stat().st_uid != os.getuid()
    or base.stat().st_mode & 0o077
):
    sys.exit("Require private monitoring directory")
units.mkdir(parents=True, exist_ok=True)
release = Path(tempfile.mkdtemp(dir=base, prefix="release-"))
app = release / "app"
app.mkdir()
for directory in (
    "scripts",
    "identity",
    "launcher",
    "patches",
    "config",
    "vendor",
    "upstream",
    "monitoring",
    "tests",
):
    shutil.copytree(
        src / directory,
        app / directory,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
shutil.copy2(src / "VERSION", app / "VERSION")
(release / ".openviking-venv").symlink_to(server.parents[1])
link = release / "next"
link.symlink_to(app)
os.replace(link, base / "current")
for action, schedule in [
    ("scan", "OnStartupSec=1min\nOnUnitActiveSec=5min"),
    ("evaluate", "OnCalendar=*-*-* 13:15:00\nPersistent=true"),
]:
    stem = "orca-memory-" + action
    for suffix, content in {
        "service": f"""[Unit]
Description=OpenViking memory {action}
[Service]
Type=oneshot
UMask=0077
Environment="PATH={":".join(dict.fromkeys(paths))}"
Environment=PYTHONNOUSERSITE=1
Environment=PYTHONOPTIMIZE=0
ExecStart={sys.executable} %h/.openviking/orca-monitoring/current/monitoring/monitor.py {action}
TimeoutStartSec=23min
PrivateTmp=true
NoNewPrivileges=true
""",
        "timer": f"""[Unit]
Description=Schedule OpenViking memory {action}
[Timer]
{schedule}
AccuracySec=15s
[Install]
WantedBy=timers.target
""",
    }.items():
        target = units / (stem + "." + suffix)
        if target.is_symlink() or (
            target.exists() and "OpenViking memory" not in target.read_text()
        ):
            sys.exit("Unexpected unit " + str(target))
        target.write_text(content)
ctl = ["systemctl", "--user"]
subprocess.run(ctl + ["daemon-reload"], check=True)
subprocess.run(
    ctl + ["enable", "--now", "orca-memory-scan.timer", "orca-memory-evaluate.timer"],
    check=True,
)
subprocess.run(ctl + ["start", "orca-memory-scan.service"], check=True)
print(base / "latest.md")
