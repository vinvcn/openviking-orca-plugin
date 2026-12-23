"""Compare original CLI and wrapper process inputs in a disposable installation."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    prefix = home/'adapter path'
    subprocess.run([root/'scripts/install', "--legacy-read-only",'--prefix',prefix],check=True)
    policy = prefix/'policy.json'
    sid = '11111111-1111-4111-8111-111111111111'
    other = '22222222-2222-4222-8222-222222222222'
    config = json.loads(policy.read_text())
    config.update(allowedRootSessions=[sid], isolatedAgentHomes=True,
                  sharedCodexHome=True, filterQaThreadMcp=True)
    cli = home/'orca-ide'
    cli.write_text("""#!/usr/bin/env python3
from pathlib import Path
import json,sys
Path('queried').touch()
d = {'workers': [], 'page': {'hasMore': False}} if 'worker-list' in sys.argv else {
    'chats': [{'id': '%s', 'closed': False}] if '测试工程师' in sys.argv else []}
print(json.dumps(dict(ok=True,result=d)))
""" % other)
    cli.chmod(0o700)
    for agent in ('codex','omp'):
        exe = home/agent
        exe.write_text("""#!/usr/bin/env python3
import json,os,sys
print(json.dumps([sys.argv,os.getcwd(),sys.stdin.read(),{k:v for k,v in os.environ.items() if k not in ('SHLVL','_','PWD','OLDPWD')}],sort_keys=True))
print('stderr sentinel',file=sys.stderr)
sys.exit(17)
""")
        exe.chmod(0o700)
        wrapper = prefix/'current'/('orca-'+agent)
        launch = ['-c','model="test model"','app-server'] if agent=='codex' else ['acp']
        for enabled, structured, session, args in [
            (False,True,sid,launch),(True,False,sid,launch),
            (True,True,sid,['--version']),(True,True,other,launch),
            (True,True,sid,['--help']),(True,True,sid,['exec','a b','$HOME','*'])]:
            policy.write_text(json.dumps(dict(config,enabled=enabled)))
            env = dict(PATH=tmp+':'+os.environ['PATH'], HOME=tmp, CODEX_HOME=tmp+'/old',
                       PI_CODING_AGENT_DIR=tmp+'/old omp', ORCA_AGENT_SESSION_ID=session,
                       ORCA_STRUCTURED_SESSION=str(int(structured)))
            def run(program):
                r = subprocess.run([program,*args],env=env,cwd=tmp,capture_output=True,
                                   input=b'{"method":"thread/start","params":{"config":{"mcp_servers.openviking-test.command":"fixture"}}}\n',timeout=6)
                return r.returncode,r.stdout,r.stderr
            assert run(wrapper)==run(exe)
            marker=home/'queried'
            assert marker.exists()==(session==other)
            marker.unlink(missing_ok=True)
    assert not (prefix/'profiles').exists()
    print('12 pass-through cases passed')
