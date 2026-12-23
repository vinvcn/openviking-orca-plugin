import test from 'node:test';
import assert from 'node:assert/strict';
import {guidance} from '../identity/guidance.mjs';

const policy = {enabled:true,allowedRootSessions:['qa','other'],disabledSessions:[],
  memoryGuidanceRoots:['qa']};
const env = {ORCA_AGENT_SESSION_ID:'qa',OV_ORCA_USER:'qa-bot'};
const bot = {root:'qa',role:'bot',state:'bound',allowMemory:true,user:'qa-bot'};
const pending = {root:'qa',dispatch:'task',state:'pending',candidateUser:'qa-bot'};
const worker = {...bot,role:'worker',dispatch:'task'};
const child = {...env,ORCA_AGENT_SESSION_ID:'child',OV_ORCA_DISPATCH:'task'};

test('selected QA bot and direct workers receive static advice without memory',()=>{
  const result=guidance(policy,bot,env);
  assert.deepEqual(Object.keys(result),['instructions']);
  assert.match(result.instructions,/禁止使用工具/);
  assert.match(result.instructions,/viking:\/\/~\/memories/);
  const limited={...policy,memoryGuidanceWorkersOnly:true};
  assert.deepEqual(guidance(limited,bot,env),{});
  for (const id of [pending,worker]) {
    assert.deepEqual(guidance(limited,id,child),result);
    assert.deepEqual(guidance({...policy,memoryGuidanceBotsOnly:true},id,child),{});
    for (const change of [{enabled:false},{memoryGuidanceRoots:undefined},
      {memoryGuidanceRoots:['other']},{allowedRootSessions:[]},
      {disabledSessions:['child']},{disabledSessions:['qa']}])
      assert.deepEqual(guidance({...policy,...change},id,child),{});
    assert.deepEqual(guidance(policy,{...id,dispatch:'different'},child),{});
    assert.deepEqual(guidance(policy,id,{...child,OV_ORCA_USER:'fullstack-bot'}),{});
  }
  assert.deepEqual(guidance(policy,{...worker,allowMemory:false},child),{});
  assert.deepEqual(guidance(policy,{...bot,root:'other'},env),{});
});
