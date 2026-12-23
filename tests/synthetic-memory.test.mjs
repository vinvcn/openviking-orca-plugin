import test from 'node:test';
import assert from 'node:assert/strict';
import {syntheticMemory} from '../lab/synthetic-memory.mjs';
import {trialMessage} from '../identity/remember.mjs';
const qa={state:'bound',account:'orca',role:'bot',user:'qa-bot',root:'parent',allowMemory:true};
const dev={...qa,user:'fullstack-bot',root:'other'};
const worker=id=>({...id,role:'worker',dispatch:'direct'});
const grant={root:qa.root,botTag:'TEST12345',workerTag:'DEMO67890',expiresAt:2000};
const message=id=>({role:'user',content:trialMessage(grant,id,1000)});

test('capture needs root opt-in, skips extra data and cannot overwrite',()=>{
  const db=syntheticMemory(), m=message(qa);
  assert.equal(db.capture(qa,m),'off');
  db.enable(qa,true);
  for (const bad of [{...m,role:'assistant'},{...m,extra:true},{...m,content:m.content+' private'},
    {...m,content:'credentials'}, {...m,content:m.content.replace('发布','回归')}])
    assert.equal(db.capture(qa,bad),'skipped');
  assert.equal(db.capture({...qa,root:'other'},m),'off');
  assert.equal(db.capture(qa,m),'created');
  assert.equal(db.capture(worker(qa),m),'duplicate');
  assert.equal(db.capture(qa,{...m,content:m.content.replace('TEST','NEXT')}),'conflict');
  assert.equal(db.read(worker(qa),qa.user,'蓝杉'),grant.botTag);
  db.enable(qa,false);
  assert.equal(db.capture(worker(qa),message(worker(qa))),'off');
});

test('sharing is explicit, per record, revocable and read-only',()=>{
  const db=syntheticMemory();
  db.enable(qa,true);
  for (const id of [qa,worker(qa)]) assert.equal(db.capture(id,message(id)),'created');
  const read=id=>db.read(id,qa.user,'蓝杉');
  assert.equal(read(dev),undefined);
  assert.throws(()=>db.share(worker(qa),'蓝杉',dev.user,true));
  db.share(qa,'蓝杉',dev.user,true);
  for(const id of [dev,worker(dev)]){
    assert.equal(read(id),grant.botTag);
    assert.equal(db.read(id,qa.user,'赤松'),undefined);
    assert.equal(db.capture(id,message(qa)),'off');
    assert.throws(()=>read({...id,state:'pending'}));
    assert.throws(()=>read({...id,account:'other'}));
  }
  db.share(qa,'蓝杉',dev.user,false);
  assert.equal(read(worker(dev)),undefined);
});
