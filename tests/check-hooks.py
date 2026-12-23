from pathlib import Path
from tempfile import TemporaryDirectory
import shutil, subprocess, sys

root = Path(__file__).resolve().parents[1]
with TemporaryDirectory() as tmp:
    prefix = Path(tmp) / "pilot directory"
    subprocess.run([root / "scripts/install", "--legacy-read-only", "--prefix", prefix], check=True)
    dest = (prefix / "current").resolve()
    for f in ["overlay-worker.py", "hooks.py", "hooks-probe.ts"]:
        shutil.copyfile(root / "tests" / f, dest / f)
    shutil.copyfile(root / "tests/mock-backend.mjs", dest / "hook/lib/backend.mjs")
    if "--capture" in sys.argv:
        backend = dest / "hook/lib/backend.mjs"
        backend.write_text(
            backend.read_text().replace("autoCapture:false", "autoCapture:true")
        )
        http = dest / "hook/lib/ov-http.mjs"
        old = http.read_text()
        guard = "    if (!(await admit())"
        assert old.count(guard) == 1
        http.write_text(
            'import {appendFileSync as recordAttempt} from "node:fs";\n'
            + old.replace(
                guard,
                """    if (init.method === "POST" && !path.startsWith("/api/v1/search/"))
      recordAttempt(process.env.HOME+"/attempts", path.split("?")[0].replace(/sessions[/][^/]+/, "sessions/ID")+"\\n");
"""
                + guard,
            )
        )
    if "--recall" in sys.argv:
        backend = dest / "hook/lib/backend.mjs"
        backend.write_text(
            backend.read_text().replace("autoRecall:false", "autoRecall:true")
        )
    p = dest / "overlay-wrapper.py"
    p.write_text(p.read_text().replace("ROOT/'pi/index.ts'", "ROOT/'hooks-probe.ts'"))
    options = sys.argv[1:]
    if not set(options).intersection({"codex", "omp"}):
        options.extend(["codex", "omp"])
    subprocess.run(
        [sys.executable, "hooks.py", *options], cwd=dest, check=True, timeout=100
    )
