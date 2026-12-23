import {setTimeout as delay} from 'node:timers/promises';
export async function choose(lookup, workerHint, budget=900){
 const end=performance.now()+budget; let backoff=70;
 const off={state:'off'};
 do {
  const left=Math.floor(end-performance.now());
  if(left<=0)return off;
  const r=await lookup(left);
  if(performance.now()>=end)return off;
  if(r.state==='bound' && r.allowMemory && r.role==='bot' && !workerHint)
   return {state:'bound',role:'bot',user:r.user};
  if(r.dispatch && ((r.state==='pending' && r.candidateUser) ||
    (r.state==='bound' && r.role==='worker' && r.allowMemory)))
   return {state:r.state,role:'worker',user:r.user??r.candidateUser,dispatch:r.dispatch,root:r.root};
  if(!workerHint || !['unmatched','changed'].includes(r.reason))return off;
  await delay(Math.min(backoff,Math.max(0,end-performance.now())));
  backoff=Math.min(360,backoff*2);
 }while(true)
}
