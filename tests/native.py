"""Install the identity-only variant into an isolated temporary prefix."""

import shutil, subprocess, sys, tempfile, json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    prefix = Path(tmp) / "native directory"
    subprocess.run([root / "scripts/install", "--prefix", prefix], check=True)
    release = (prefix / "current").resolve()
    assert (release / "IDENTITY_ONLY").exists()
    assert not (release / "hook/lib/catalog.mjs").exists()
    assert not (release / "recall.mjs").exists()
    assert not (release / "legacy_recall.py").exists()
    subprocess.run([root / "scripts/doctor", "--prefix", prefix], check=True)
    subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
      import assert from 'node:assert/strict';
      import {pilotConfig} from './hook/lib/backend.mjs';
      process.env.OV_ORCA_USER='qa-bot';
      for(const enabled of [false,true]){
        const options={enabled,autoCapture:enabled,autoRecall:enabled,
          mcpEnabled:enabled,autoCommitOnCompact:enabled,sessionHistoryPointer:enabled,
          sealSecrets:enabled,takeoverEnabled:enabled,recallRewrite:'client'};
        const config=pilotConfig({...options,user:'other',account:'other'});
        for (const [k,v] of Object.entries(options)) assert.equal(config[k],v);
        assert.equal(config.user,'qa-bot');
        assert.equal(config.account,'orca');
      }
    """,
        ],
        cwd=release,
        check=True,
    )
    assert len(json.loads((release / "native-hooks.json").read_text())) == 14
    assert (
        subprocess.run(
            [root / "scripts/install", "--legacy-read-only", "--prefix", prefix],
            capture_output=True,
        ).returncode
        != 0
    )
    for name in ["overlay-worker.py", "native-proxy.py"]:
        shutil.copyfile(root / "tests" / name, release / name)
    shutil.copyfile(root / "tests/mock-backend.mjs", release / "hook/lib/backend.mjs")
    modes = [
        flag
        for flag in ("--end-only", "--worker-end", "--worker-pending")
        if flag in sys.argv
    ]
    if not modes:
        subprocess.run(
            [sys.executable, "native-proxy.py"], cwd=release, check=True, timeout=55
        )

    for name in ["hooks.py", "hooks-probe.ts"]:
        shutil.copyfile(root / "tests" / name, release / name)
    wrapper = release / "overlay-wrapper.py"
    wrapper.write_text(
        wrapper.read_text()
        .replace("FORWARD = [", "FORWARD = ['P3_FIXTURE','P3_PORT',")
        .replace("ROOT/'pi/index.ts'", "ROOT/'hooks-probe.ts'")
    )
    if not modes:
        shutil.copyfile(root / "tests/native-filter.py", release / "native-filter.py")
        subprocess.run(
            [sys.executable, "native-filter.py"], cwd=release, check=True, timeout=70
        )
    backend = release / "hook/lib/backend.mjs"
    backend.write_text(
        backend.read_text()
        .replace("autoRecall:false", "autoRecall:true")
        .replace("autoCapture:false", "autoCapture:true")
    )
    modes = modes or ["--end-only", "--worker-end", "--worker-pending", "omp"]
    for mode in modes:
        subprocess.run(
            [sys.executable, "hooks.py", "--recall", "--capture", "codex", mode],
            cwd=release,
            check=True,
            timeout=110,
        )
    assert not (release / "schemas").exists()
