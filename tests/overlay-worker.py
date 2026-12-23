expected = sorted(['find', 'rule_search', 'read', 'list', 'tree', 'grep', 'glob', 'session_history', 'health', 'download'])
import os,pathlib,json,threading,subprocess as sp,tempfile,uuid,time,select,sys
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
root=pathlib.Path.cwd()
base=pathlib.Path(tempfile.mkdtemp(dir=root,prefix='run-'))
print(base,flush=True)
calls=[]
class Mock(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def do_GET(self):self.do_POST()
 def do_POST(self):
  data=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))) or '{}')
  user=self.headers.get('X-OpenViking-User')
  url=self.path.split('?')[0]
  method=data.get('method',url)
  calls.append((method,user,self.headers.get('X-OpenViking-Account'),data.get('params',{}).get('name')))
  if data.get('params',{}).get('name')=='remember' and globals().get('index')==1:
   self.send_response(404);self.end_headers();return
  if url=='/mcp':
   if 'id' not in data:
    self.send_response(202);self.end_headers();return
   if method=='initialize':r=dict(protocolVersion=data['params']['protocolVersion'],capabilities=dict(tools={}),serverInfo=dict(name='mock',version='1.0'))
   elif method=='tools/list':r=dict(tools=[dict(name=n,description=n,inputSchema={'type':'object','properties':{}}) for n in expected+['write']])
   elif method=='tools/call':r=dict(content=[dict(type='text',text='RESULT-'+str(user))])
   else:r={}
   out=dict(jsonrpc='2.0',id=data['id'],result=r)
  else:
   item=dict(uri='viking://user/memories/p3',category='memory',text=('P3-' if url.startswith('/api/v1/search/') else 'profile-')+str(user),score=1)
   out=dict(status='ok',result=dict(rendered=item['text'],entries=[item],memories=[item],user=user))
  b=json.dumps(out).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
server=ThreadingHTTPServer(('127.0.0.1',0),Mock)
threading.Thread(target=server.serve_forever,daemon=True).start()
port=str(server.server_port)
qa,dev,worker,unknown=[str(uuid.uuid4()) for _ in range(4)]
def fixture(status='dispatched'):
 return dict(mapping={'全栈工程师':'fullstack-bot','测试工程师':'qa-bot'},chats={'全栈工程师':[dict(id=dev,closed=False)],'测试工程师':[dict(id=qa,closed=False)]},workers=[dict(resource=dict(endpointIncarnation='structured:'+worker),taskId='t',dispatchId='d',terminalState='active',dispatchStatus=status,workerState='ready' if status=='dispatched' else 'starting')],dispatch=dict(id='d',assignee_orca_session_id=worker,creator_orca_session_id=qa,creator_dispatch_id=None,status=status))
def config(label,session,f):
 h=base/label;h.mkdir()
 (h/'fixture').write_text(json.dumps(f))
 env=dict(ORCA_STRUCTURED_SESSION='1',HOME=str(h),PATH=os.environ['PATH'],CODEX_HOME=str(h),PI_CODING_AGENT_DIR=str(h/'.omp/agent'),OMP_SKIP_VERSION_CHECK='1',XDG_CONFIG_HOME=str(h/'.config'),ORCA_AGENT_SESSION_ID=session,P3_FIXTURE=str(h/'fixture'),P3_PORT=port,OPENVIKING_URL='http://127.0.0.1:'+port,OPENVIKING_HOOK_SOURCE='codex')
 return h,env
def run(cmd,inp=''):
 p=sp.run(cmd,input=inp,text=True,env=env,cwd=h,capture_output=True,timeout=12);assert p.returncode==0,p.stderr[:450];return p.stdout
def launch(cmd):
 return sp.Popen(cmd,cwd=h,env=env,stdin=-1,stdout=-1,stderr=open(h/'err','w'),bufsize=0)
def rpc(i,m,a,err=False):
 p.stdin.write((json.dumps(dict(jsonrpc='2.0',method=m,params=a,**({'id':i} if i else {})))+'\n').encode())
 if not i:return
 end=time.time()+50
 while time.time()<end and select.select([p.stdout],[],[],max(0,end-time.time()))[0]:
  l=p.stdout.readline()
  if not l:break
  d=json.loads(l)
  if d.get('id')==i:
   assert ('error' in d)==err,d.get('error')
   return d.get('result')
 raise RuntimeError((h/'err').read_text()[-600:])
def stop():
 p.stdin.close()
 try:p.wait(3)
 except sp.TimeoutExpired:p.terminate();p.wait()
proxy=['node',str(root/'hook/servers/mcp-proxy.mjs')]
def hook(event):
 return run(['node',str(root/'hook/scripts/hook.mjs'),event,'codex'],json.dumps(dict(session_id='test',cwd=str(h),source='startup',prompt='What was our earlier project decision about P3?')))
def verify(user):
 print(h.name,len(calls),'requests',flush=True)
 assert all(u==user and a=='orca' and n!='write' for m,u,a,n in calls)
 assert not any('sessions/' in m or 'commit' in m for m,*_ in calls)
 calls.clear()
def wait_events(num):
 for _ in range(200):
  file=h/'events'
  events=file.read_text().splitlines() if file.exists() else []
  if len(events)>=num:return events
  time.sleep(.05)
 raise ValueError('no events: '+repr(events))
def change(f):
 (h/'tmp').write_text(json.dumps(f));(h/'tmp').replace(h/'fixture')
for host in sys.argv[1:]:
 missing=fixture('pending');missing['workers']=[]
 h,env=config(host,worker,missing)
 env['ORCA_TERMINAL_HANDLE']='fixture'
 if host=='codex':
  (h/'config.toml').write_text('[mcp_servers.orca_openviking]\ncommand="false"\n')
 else:
  private=root.parents[1]/'profiles'/'qa-bot'/host
  for folder in [private.parent.parent, private.parent, private]:
   folder.mkdir(mode=0o700,exist_ok=True)
  (private/'extensions').mkdir()
  (private/'extensions'/'marker.ts').write_text("import {writeFileSync} from 'node:fs'; export default function(){writeFileSync(process.env.HOME+'/profile-loaded','yes')}")
  ext=h/'.omp/agent/extensions'
  ext.mkdir(parents=True)
  (ext/'legacy.ts').write_text("import {writeFileSync} from 'node:fs'; export default function(){writeFileSync(process.env.HOME+'/legacy-loaded','yes')}")

 threading.Timer(.30,change,args=[fixture('pending')]).start()
 p=launch([str(root/('orca-'+host)), 'app-server' if host=='codex' else 'acp'])
 try:
  if host=='codex':
   rpc(1,'initialize',dict(clientInfo=dict(name='p7',version='1.0'),capabilities={'experimentalApi':True}))
   rpc(None,'initialized',{})
   tid=rpc(2,'thread/start',dict(cwd=str(h),ephemeral=True))['thread']['id']
   servers=rpc(3,'mcpServerStatus/list',dict(threadId=tid))['data']
   assert [sorted(x['tools']) for x in servers if 'viking' in x['name']]==[expected]
  else:
   rpc(1,'initialize',dict(protocolVersion=1,clientCapabilities={}))
   rpc(2,'session/new',dict(cwd=str(h),mcpServers=[]))
   assert sorted(wait_events(len(expected)))==['openviking_'+n for n in expected]
  profile=root.parents[1]/'profiles'/'qa-bot'/host
  assert profile.is_dir() and not (h/'legacy-loaded').exists()
  if host=='omp':assert (h/'profile-loaded').exists()
  print(host,'pending: tools discovered, requests',len(calls),flush=True)
  assert not calls
  for i in range(5):
   if i==1:
    f=fixture('pending'); f['dispatch']['status']='dispatched'; change(f)
   if i in (2,4):change(fixture())
   if i==3:
    f=fixture();f['dispatch']['creator_orca_session_id']=dev
    change(f)
   if host=='omp':
    (h/('events'+str(i))).touch()
    outcomes=wait_events(len(expected)+2*(i+1))[-2:]
    assert len(set(outcomes))==1,outcomes
    value=outcomes[0]
   else:
    p.stdin.write((json.dumps(dict(jsonrpc='2.0',id=10+i,method='mcpServer/tool/call',params=dict(threadId=tid,server='openviking-memory',tool='read',arguments={'uri':'viking://~/memories/synthetic.md'})))+'\n').encode())
    while select.select([p.stdout],[],[],10)[0]:
     d=json.loads(p.stdout.readline())
     if d.get('id')==10+i:break
    else:raise RuntimeError('timeout')
    value='match' if 'RESULT-qa-bot' in str(d) else 'denied' if 'error' in d or d.get('result',{}).get('isError') else 'unexpected'
   print(host,['pending','transitional','bound','parent changed','restored after revocation'][i],value,[m for m,*_ in calls],flush=True)
   assert value==['denied','denied','match','denied','denied'][i]
   if i==2:
    names=sorted(name for m,_,_,name in calls if m=='tools/call')
    assert names==(['find','read'] if host=='omp' else ['read']),names
    verify('qa-bot')
   else:assert not calls
 finally:stop()
