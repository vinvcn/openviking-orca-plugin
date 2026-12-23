import test from 'node:test';
import assert from 'node:assert/strict';
import {trialMessage, matchesTrial} from '../identity/remember.mjs';

const grant={root:'parent',expiresAt:2000,botTag:'TEST12345',workerTag:'DEMO67890'};
const qa={user:'qa-bot',role:'bot',root:'parent'};
const message=trialMessage(grant,qa,1000);

test('remember is bound to one QA parent, role and deadline',()=>{
 assert.ok(message.includes(grant.botTag));
 assert.ok(trialMessage(grant,{...qa,role:'worker'},1000).includes(grant.workerTag));
 for(const identity of [{...qa,user:'fullstack-bot'},{...qa,root:'other'},{...qa,role:'unknown'}])
  assert.equal(trialMessage(grant,identity,1000),undefined);
 for(const g of [null,{...grant,expiresAt:1000},{...grant,expiresAt:2000000},{...grant,botTag:'bad'}])
  assert.equal(trialMessage(g,qa,1000),undefined);
});
test('only the exact synthetic message is accepted',()=>{
 const m={role:'user',content:message};
 assert.ok(matchesTrial({messages:[m]},message));
 for(const value of [null,{}, {messages:[m,m]}, {messages:[m],extra:true},
  {messages:[{...m,content:'other'}]}, {messages:[{...m,role:'assistant'}]},
  {messages:[{...m,extra:true}]}]) assert.equal(matchesTrial(value,message),false);
});
