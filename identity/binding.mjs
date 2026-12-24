import {inspect} from './backend.mjs';
export {inspect,pilotHeaders,pilotConfig} from './backend.mjs';
let bound, root, last;
export function currentTrial(){return last?.trial}
let revoked=false;
export async function access(){
 if(revoked) return 'off';
 try{
  let r=await inspect();
  // The first ACP turn can span pending -> dispatched. Never grant on
  // mismatched snapshots. Re-read both sides once, then check every pin.
  if(r.reason==='changed' && process.env.OV_ORCA_DISPATCH){
    if(!bound) return 'off';
    if(bound.delivery==='pending') r=await inspect();
  }
  if(revoked) return 'off';
  last = r;
  const user=r.user??r.candidateUser;
  const expected=process.env.OV_ORCA_DISPATCH||'';
  const isWorker=expected!=='' && r.dispatch===expected;
  // Hooks run in separate processes, so pin the parent from launch as well.
  if(isWorker && (!r.root || r.root!==process.env.OV_ORCA_ROOT)) throw Error();
  const isBot=!expected && r.role==='bot' && !r.dispatch;
  if((bound && bound.root!==r.root) || (root && root!==r.root)) throw Error();
  if(!(isWorker || isBot) || user!==process.env.OV_ORCA_USER ||
     !['pending','bound'].includes(r.state) || (bound && r.state!=='bound')) throw Error();
  root = r.root;
  if(r.state==='bound' && r.allowMemory && (r.role==='worker'||isBot)) {bound=r;return 'bound'}
  if(isWorker && r.state==='pending') return 'pending';
 }catch{}
 revoked=true;
 return 'off';
}
export async function eligible(){return await access()!=='off'}
export async function admit(){return await access()==='bound'}
import {readFileSync} from 'node:fs';
import {guidance} from './guidance.mjs';
export async function memoryInstructions(){
  try {
    const policy = JSON.parse(readFileSync(new URL('../../../../policy.json',import.meta.url)));
    if (!revoked && Array.isArray(policy.memoryGuidanceRoots) && policy.memoryGuidanceRoots.length)
      return guidance(policy, await inspect(), process.env);
  } catch {}
  return {};
}
