from pathlib import Path
from tempfile import TemporaryDirectory
import json,shutil,subprocess,sys
root=Path(__file__).resolve().parents[1]
with TemporaryDirectory() as tmp:
 prefix=Path(tmp)/'pilot directory'
 subprocess.run([root/'scripts/install', "--legacy-read-only",'--prefix',prefix],check=True)
 dest=(prefix/'current').resolve()
 for f in ['remember.py','pi-probe.ts','overlay-worker.py','overlay.py']:
  shutil.copyfile(root/'tests'/f,dest/f)
 shutil.copyfile(root/'tests/mock-backend.mjs',dest/'hook/lib/backend.mjs')
 p=dest/'overlay-wrapper.py'
 p.write_text(p.read_text().replace("FORWARD = [","FORWARD = ['P3_FIXTURE','P3_PORT',").replace("ROOT/'pi/index.ts'","ROOT/'pi-probe.ts'"))
 for test in [['remember.py'],['overlay-worker.py','codex','omp'],['overlay.py'],['overlay.py','--cross']]:
  policy=prefix/'policy.json'
  policy.write_text(json.dumps(dict(json.loads(policy.read_text()),isolatedAgentHomes=test[0]=='overlay-worker.py')))
  subprocess.run([sys.executable,*test],cwd=dest,check=True,timeout=130)
