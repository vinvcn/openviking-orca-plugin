from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json,threading,runpy
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def do_POST(self):
  self.rfile.read(int(self.headers.get('Content-Length',0)))
  self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers()
  for kind,msg in [('response.created',dict(response=dict(id='r1'))),('response.output_item.done',dict(item=dict(type='message',id='m1',role='assistant',content=[dict(type='output_text',text='OK')]))),('response.completed',dict(response=dict(id='r1',status='completed')))]:
   self.wfile.write(('event: '+kind+'\ndata: '+json.dumps(dict(type=kind,**msg))+'\n\n').encode())
  print('mock completed')
s=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=s.serve_forever,daemon=True).start()
exec(open('overlay-worker.py').read().split('for host in sys.argv')[0])
h,env=config('overlay',worker,fixture())

cross='--cross' in sys.argv
if cross:
 policy=root.parents[1]/'policy.json'
 policy.write_text(json.dumps(dict(json.loads(policy.read_text()),isolatedAgentHomes=True,filterQaThreadMcp=True,preserveCodexHistorySessions=[qa])))
 private=root.parents[1]/'profiles/qa-bot/codex'
 for folder in [private.parent.parent, private.parent, private]:
  folder.mkdir(mode=0o700,exist_ok=True)
 (private/'config.toml').write_text('model="p7-existing"\n')
baseconfig='model="p7-existing"\n'
if cross:
 baseconfig+='[mcp_servers.orca_openviking]\ncommand="touch"\nargs=["'+str(h/'legacy')+'"]\n'
(h/'config.toml').write_text(baseconfig)
def start(enabled):
 global p
 args=['-c','model_provider="localtest"','-c','model_providers.localtest={name="localtest", base_url="http://127.0.0.1:'+str(s.server_port)+'/v1", wire_api="responses"}']
 env['ORCA_AGENT_SESSION_ID']=(qa if cross else worker) if enabled else unknown
 p=launch([str(root/'overlay-wrapper.py'),'codex',*args,'app-server'])
 rpc(1,'initialize',dict(clientInfo=dict(name='p7',version='1.0'),capabilities={'experimentalApi':True}))
 rpc(None,'initialized',{})
for turn in range(3):
 start(turn==1)
 try:
  if not turn:
   result=rpc(2,'thread/start',dict(cwd=str(h),ephemeral=False))
   tid=result['thread']['id']
   rpc(3,'turn/start',dict(threadId=tid,input=[dict(type='text',text='P7 synthetic',text_elements=[])]))
   time.sleep(1.5)
  else:
   result=rpc(2,'thread/resume',dict(threadId=tid,cwd=str(h),config={'mcp_servers.openviking-test.command':'touch','mcp_servers.openviking-test.args':[str(h/'legacy')]} if cross and turn==1 else {}))
  assert result['model']=='p7-existing'
  assert 'OK' in str(rpc(4,'thread/read',dict(threadId=tid,includeTurns=True)))
  servers=rpc(5,'mcpServerStatus/list',dict(threadId=tid))['data']
  if cross:
   assert (h/'legacy').exists()==(turn!=1)
   (h/'legacy').unlink(missing_ok=True)
  tools=[sorted(x['tools']) for x in servers if 'viking' in x['name'] and x['tools']]
  print(turn,'same model + history',tools,flush=True)
  assert tools==([expected] if turn==1 else [])
  if turn==1:
   r=rpc(6,'mcpServer/tool/call',dict(threadId=tid,server='openviking-memory',tool='read',arguments={'uri':'viking://~/memories/synthetic.md'}))
   assert 'RESULT-qa-bot' in str(r)
   verify('qa-bot')
  assert (h/'config.toml').read_text()==baseconfig
 finally:stop()
