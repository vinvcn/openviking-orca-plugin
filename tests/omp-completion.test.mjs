import test from "node:test";
import assert from "node:assert/strict";
import {watchCompletion, completionBranch} from "../identity/omp-completion.mjs";
import {resumeTurns} from "../upstream/examples/agent-hook-plugin/lib/flow/turns.mjs";

test("report keeps only matching visible text and survives cursor replay", async () => {
  const previous = process.env.OV_ORCA_DISPATCH;
  process.env.OV_ORCA_DISPATCH = "fixture";
  try {
    const events = {};
    const batches = [];
    watchCompletion({on: (event, fn) => { events[event] = fn; }},
      branch => batches.push(completionBranch(branch)));
    const call = {type:"toolCall", name:"bash", id:"r",
      arguments:{command:"orca-ide orchestration send --type worker_done"}};
    const stream = {role:"assistant",content:[
      {type:"thinking",thinking:"excluded"}, {type:"text",text:"Visible report"},call]};
    events.message_update({message:stream});
    const ctx = {sessionManager:{getBranch:()=>[]}};
    const event = {toolName:call.name,toolCallId:call.id,input:call.arguments};
    await events.tool_call({...event,input:{command:"echo ok"}},ctx);
    assert.equal(batches.length,0);
    await events.tool_call(event,ctx);
    assert.deepEqual(batches[0][0].message.content,[stream.content[1],call]);
    const saved = [{id:"persisted",message:stream}];
    const turns = b => b.map(e => ({role:"assistant", turnId:e.id}));
    const cursor = resumeTurns(turns(batches[0]),{}).cursorAfter(1);
    assert.deepEqual(resumeTurns(turns(completionBranch(saved)),cursor).turns,[]);
    assert.equal(saved[0].id,"persisted");
    events.message_update({message:stream});
    await events.tool_call({...event,toolCallId:"other"},ctx);
    assert.equal(batches[1][0].message.content.length,1);
    assert.equal(batches[1][0].message.content[0].id,"other");
  } finally {
    if(previous === undefined) delete process.env.OV_ORCA_DISPATCH;
    else process.env.OV_ORCA_DISPATCH = previous;
  }
});

test("tool-only reporting exposes literal body only for the pinned dispatch", () => {
  const previous = process.env.OV_ORCA_DISPATCH;
  process.env.OV_ORCA_DISPATCH = "ctx_fixture";
  try {
    const content = command => completionBranch([{message:{role:"assistant",content:[
      {type:"toolCall",name:"bash",id:"r",arguments:{command}}]}}])[0].message.content;
    const cmd = "orca-ide orchestration send --type worker_done --dispatch-id ctx_fixture --body ";
    assert.deepEqual(content(cmd+"'Report EX-1234'")[0],{type:"text",text:"Report EX-1234"});
    assert.equal(content(cmd+'"$VALUE"').length,1);
    assert.equal(content(cmd+"'Report' && echo ok").length,1);
    assert.equal(content(cmd.replace("ctx_fixture","ctx_other")+"'Report'").length,1);
  } finally {
    if(previous === undefined) delete process.env.OV_ORCA_DISPATCH;
    else process.env.OV_ORCA_DISPATCH = previous;
  }
});
