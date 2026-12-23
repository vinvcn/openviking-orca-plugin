"""Exercise actual proxy forwarding, rejected inputs and non-idempotent failures."""
exec(open('overlay-worker.py').read().split('for host in sys.argv')[0])
for index,session in enumerate([qa,worker]):
 f=fixture()
 f['trial']='synthetic probe'
 h,env=config('remember-'+str(index),session,f)
 env.update(OV_ORCA_ROOT=qa if index else '',OV_ORCA_USER='qa-bot',OV_ORCA_DISPATCH='d' if index else '')
 p=launch(proxy)
 try:
  rpc(1,'initialize',dict(protocolVersion='2025-03-26',clientInfo=dict(name='probe',version='1'),capabilities={}))
  assert 'remember' in [t['name'] for t in rpc(2,'tools/list',{})['tools']]
  def submit(i,text,err):
   rpc(i,'tools/call',dict(name='remember',arguments=dict(messages=[dict(role='user',content=text)])),err=err)
  submit(3,'not authorized',True)
  assert not calls
  f.pop('trial')
  change(f)
  submit(4,'synthetic probe',True)
  assert not calls
  f['trial']='synthetic probe'
  change(f)
  submit(5,'synthetic probe',bool(index))
  submit(6,'synthetic probe',True)
  assert sum(name=='remember' for *_,name in calls)==1
  verify('qa-bot')
 finally:stop()
