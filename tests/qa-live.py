"""Opt-in, isolated QA home probe. Never print IDs, memory content or headers."""
import argparse, json, os, subprocess, tempfile, time, uuid, select
from pathlib import Path

parser = argparse.ArgumentParser()
expected = sorted(['find', 'rule_search', 'read', 'list', 'tree', 'grep', 'glob', 'session_history', 'health', 'download'])
parser.add_argument('--shared-codex-home',action='store_true')
parser.add_argument('--staged',type=Path,help='Check an existing shared QA launcher without changing policy')
options = parser.parse_args()
shared = options.shared_codex_home or bool(options.staged)
root = Path(__file__).resolve().parents[1]
env = dict(PATH=os.environ['PATH'], HOME=os.environ['HOME'], ORCA_CLI_COMMAND='orca-ide')
def query(*args):
    data = json.loads(subprocess.check_output(['orca-ide', *args, '--json'], env=env, timeout=20))
    if not data['ok']:
        raise RuntimeError('Orca unavailable')
    return data['result']

def check(ok, name):
    if not ok:
        raise RuntimeError(name)

def codex_catalog(release, tmp, session, structured):
    home = Path(tmp)/('structured' if structured else 'ordinary')
    home.mkdir()
    preserved = structured and options.staged and session in policy.get('preserveCodexHistorySessions',[])
    if structured:
        (home/'config.toml').write_text('[mcp_servers.orca_openviking]\ncommand="false"\n')
    context = dict(env, CODEX_HOME=str(home))
    if structured and shared:
        context.update({k:v for k,v in os.environ.items() if k.lower() in ('https_proxy','http_proxy','all_proxy','no_proxy')})
    if structured:
        context.update(ORCA_STRUCTURED_SESSION='1', ORCA_AGENT_SESSION_ID=session)
    with subprocess.Popen([release/'orca-codex','app-server'],
            cwd=home, env=context, stdin=-1, stdout=-1, stderr=-3, bufsize=0) as p:
        def request(i, method, **params):
            msg=dict(jsonrpc='2.0',method=method,params=params)
            if i: msg['id']=i
            p.stdin.write((json.dumps(msg)+'\n').encode())
            if not i: return
            end=time.monotonic()+60
            while select.select([p.stdout],[],[],max(0,end-time.monotonic()))[0]:
                line=p.stdout.readline()
                if not line: break
                reply=json.loads(line)
                if reply.get('id')==i:
                    check('result' in reply,method+' code='+str(reply.get('error',{}).get('code')))
                    return reply['result']
            raise RuntimeError(method)
        try:
            request(1,'initialize',clientInfo=dict(name='qa-local',version='1'),capabilities={'experimentalApi':True})
            request(None,'initialized')
            account=request(10,'account/read',refreshToken=False)
            config = {
                'mcp_servers.openviking-test.command':'touch',
                'mcp_servers.openviking-test.args':[str(home/'legacy-started')],
                'mcp_servers.orca_openviking.url':'http://127.0.0.1:1/mcp',
                'mcp_servers.control.command':'touch',
                'mcp_servers.control.args':[str(home/'control-started')],
            } if structured else {}
            thread=request(2,'thread/start',cwd=str(home),ephemeral=True,config=config)
            tid=thread['thread']['id']
            if structured:
                if shared and not preserved:
                    check(account.get('account'), 'Shared Codex account missing')
                print('Temporary history fixture: account present=' if preserved else 'QA profile: account present=',bool(account.get('account')),
                      'auth required=',account.get('requiresOpenaiAuth'),
                      'model=',thread.get('model'),'provider=',thread.get('modelProvider'),flush=True)
            servers=request(3,'mcpServerStatus/list',threadId=tid)['data']
            if structured:
                check(not (home/'legacy-started').exists(), 'Legacy MCP started')
                check((home/'control-started').exists(), 'Unrelated control missing')
            tools=[(s['name'],sorted(s['tools'])) for s in servers if 'viking' in s['name'] and (not preserved or s['tools'])]
            check(tools==([('openviking-memory',expected)] if structured else []),'Codex catalog')
            if structured and options.staged:
                res=request(4,'mcpServer/tool/call',threadId=tid,server='openviking-memory',
                            tool='find',arguments={'query':'synthetic-qa-'+uuid.uuid4().hex})
                check(res.get('content') and not res.get('isError'), 'Staged QA lookup failed')
                health=request(5,'mcpServer/tool/call',threadId=tid,server='openviking-memory',
                               tool='health',arguments={})
                check(health.get('content') and not health.get('isError'), 'Health check failed')
                print('Staged Codex synthetic find and health passed')
            print('Isolated Codex structured=',structured,'Viking servers=',len(tools),flush=True)
        finally:
            p.terminate()
            try: p.wait(5)
            except subprocess.TimeoutExpired: p.kill()

if options.staged:
    prefix=options.staged.absolute()
    policy=json.loads((prefix/'policy.json').read_text())
    chats=[c for c in query('bot','chats','--bot','测试工程师')['chats'] if not c['closed']]
    homes=[c['id'] for c in chats if c['home']]
    selected=policy['allowedRootSessions']
    check(len(homes)==1 and homes[0] in selected and set(selected) <= {c['id'] for c in chats}
          and not set(selected).intersection(policy['disabledSessions'])
          and all(policy.get(k) is True for k in ('enabled','isolatedAgentHomes','sharedCodexHome','filterQaThreadMcp')), 'Wrong QA policy')
    for session in selected:
        with tempfile.TemporaryDirectory() as tmp:
            if session==homes[0]:
                codex_catalog(prefix/'current',tmp,session,False)
            codex_catalog(prefix/'current',tmp,session,True)
    raise SystemExit(0)

with tempfile.TemporaryDirectory() as tmp:
    prefix = Path(tmp)/'adapter'
    subprocess.run([root/'scripts/install', "--legacy-read-only", '--prefix', prefix], check=True, env=env)
    release = prefix/'current'
    policy = prefix/'policy.json'
    cfg = json.loads(policy.read_text())
    chats = [c for c in query('bot','chats','--bot','测试工程师')['chats'] if not c['closed']]
    homes = [c['id'] for c in chats if c['home']]
    check(len(homes)==1, 'No unique QA home')
    sid = homes[0]
    cfg.update(filterQaThreadMcp=True, sharedCodexHome=shared, enabled=True, isolatedAgentHomes=True, allowedRootSessions=[sid])
    policy.write_text(json.dumps(cfg))
    def plan(session):
        start = time.monotonic()
        result = json.loads(subprocess.check_output(['node',release/'start.mjs'],
            env=dict(env, ORCA_AGENT_SESSION_ID=session), timeout=4))
        print('plan',result['state'],result.get('role'),round(time.monotonic()-start,2),flush=True)
        return result
    check(plan(sid)==dict(state='bound',role='bot',user='qa-bot'), 'QA not bound')
    for c in chats:
        if c['id']!=sid:
            check(plan(c['id'])['state']=='off', 'Unselected chat admitted')
            break
    workers = query('orchestration','worker-list','--terminal-state','active','--full')
    matched = 0
    for w in workers['workers']:
        endpoint = (w.get('resource') or {}).get('endpointIncarnation') or ''
        if endpoint.startswith('structured:'):
            result = plan(endpoint.split(':',1)[1])
            if result['state']=='bound':
                check(result.get('role')=='worker' and result.get('user')=='qa-bot','Unexpected worker')
                matched += 1
    print('QA workers bound on first page',matched,flush=True)
    codex_catalog(release,tmp,sid,False)
    codex_catalog(release,tmp,sid,True)
    child = dict(env, ORCA_AGENT_SESSION_ID=sid, OV_ORCA_USER='qa-bot',
                 OPENVIKING_HOOK_SOURCE='codex', OPENVIKING_URL='http://127.0.0.1:1934')
    with subprocess.Popen(['node',release/'hook/servers/mcp-proxy.mjs'], cwd=tmp, env=child,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True) as proc:
        def rpc(i,method,**params):
            msg=dict(jsonrpc='2.0',id=i,method=method,params=params)
            print(json.dumps(msg),file=proc.stdin,flush=True)
            check(select.select([proc.stdout],[],[],30)[0],'Proxy timeout')
            response=json.loads(proc.stdout.readline())
            check(response.get('id')==i, 'Unexpected response')
            return response
        try:
            rpc(1,'initialize',protocolVersion='2025-03-26',capabilities={},clientInfo=dict(name='qa-probe',version='1'))
            check({t['name'] for t in rpc(2,'tools/list')['result']['tools']}==set(expected),'Catalog')
            args=dict(name='find',arguments=dict(query='synthetic-qa-probe-'+uuid.uuid4().hex))
            res=rpc(3,'tools/call',**args)
            ok='result' in res and not res['result'].get('isError') and bool(res['result'].get('content'))
            print('Synthetic find succeeded',ok,flush=True)
            cfg['disabledSessions']=[sid]
            policy.write_text(json.dumps(cfg))
            check(not rpc(4,'tools/list')['result']['tools'],'Catalog not revoked')
            check(rpc(5,'tools/call',**args)['error']['code']==-32003,'Call not revoked')
            print('Revocation passed')
            check(ok,'Synthetic lookup failed')
        finally:
            proc.terminate()
