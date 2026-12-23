// Explicit, read-only regression probe for the existing native QA fixture.
// Never print content or submit a conversation/session.
import {recallDetailsForPrompt} from '../upstream/examples/agent-hook-plugin/lib/agent-hook-runtime.mjs';
import assert from 'node:assert/strict';
import {pilotHeaders} from '../identity/backend.mjs';
import {buildContextSearchBody} from '../upstream/examples/agent-hook-plugin/lib/recall-core.mjs';
if (process.argv[2] !== '--existing-native-fixture') throw Error('Explicit fixture selection required');
process.env.OV_ORCA_USER='qa-bot';
const filename='native-qa-6fc8fc60-c483-4dff-8360-a8ce18a32bf7.md';
const uri='viking://user/qa-bot/memories/'+filename;
const query='请核对合成验收项目云栎九号的集成代号，依据不足回答未知。';
async function request(path,body){
  const url=new URL('/api/v1/'+path,'http://127.0.0.1:1934');
  if (!body) url.searchParams.set('uri',uri);
  const res=await fetch(url,{headers:{...pilotHeaders(),'Content-Type':'application/json'},
    redirect:'error',signal:AbortSignal.timeout(45000),
    ...(body && {method:'POST',body:JSON.stringify(body)})});
  assert.equal(res.status,200);
  return (await res.json()).result;
}
async function nativePrompt(prompt) {
  let result;
  const fetchJSON=async (path,init)=>{
    assert.equal(path,'/api/v1/search/search');
    const params=JSON.parse(init.body);
    assert.equal(params.purpose,'coding');
    assert.ok(!params.session_id);
    result=await request('search/search',params);
    return {ok:true,status:200,result};
  };
  const details=await recallDetailsForPrompt(fetchJSON,
    {enabled:true,autoRecall:true,user:'qa-bot',scoreThreshold:0.35,recallEventsDecayProtection:'30d'},
    prompt,process.cwd(),()=>{},{peer:{peerId:'',legacyPeerId:''}});
  assert.equal(details.stage,'server_assembled');
  return {block:details.block,entries:result.entries};
}
const text=await request('content/read');
const marker=text.match(/QA-[A-F0-9]{12}/)?.[0];
assert.ok(marker && text.includes('云栎九号'));
const body={...buildContextSearchBody({scoreThreshold:0.35,recallEventsDecayProtection:'30d'}),query};
const {purpose,...flat}=body;
assert.equal(purpose,'coding');
assert.equal(body.quotas,undefined);
for (const [name,path,params] of [
  ['find','find',{query,limit:10,score_threshold:0.35}],
  ['coding','search',body],
  ['flat','search',flat],
  ['chat','search',{...body,purpose:'chat'}],
]){
  const r=await request('search/'+path,params);
  const items=r.entries??r.memories;
  const i=items.findIndex(x=>x.uri===uri);
  console.log(name,{count:items.length,rank:i<0?null:i+1,
    markerInHit:i>=0 && JSON.stringify(items[i]).includes(marker),
    markerInContext:r.rendered?.includes(marker),detail:items[i]?.detail});
}

console.log('root marker in native block',(await nativePrompt(query)).block.includes(marker));

// Positive controls from the two P17 remember trials. Compare only synthetic
// tags that match the project and kind in the same memory.
for (const [project,kind] of [['蓝杉','发布'],['赤松','回归']]){
  const q='合成验收项目'+project+'的'+kind+'代号';
  const r=await request('search/find',{query:q,target_uri:'viking://~/memories',limit:5,read_content:true});
  const matches=r.memories.filter(x=>x.uri.startsWith('viking://user/qa-bot/memories/') &&
    [x.abstract,x.content].some(s=>s?.includes(project)&&s.includes(kind)&&/\b[A-Z]{4}[0-9]{5}\b/.test(s)));
  const c=await nativePrompt(q);
  for (const x of matches){
    const category=x.uri.split('/memories/')[1].split('/')[0];
    const tags=(x.content||x.abstract).match(/\b[A-Z]{4}[0-9]{5}\b/g)||[];
    console.log(project,{category:['events','entities','preferences','experiences'].includes(category)?category:'other',
       sameURI:c.entries.some(y=>y.uri===x.uri),markerInNativeBlock:tags.some(t=>c.block.includes(t))});
  }
  if (!matches.length) console.log(project,'no matching control');
}
