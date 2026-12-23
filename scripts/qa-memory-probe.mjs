// Explicit operator-only test. No arbitrary URI, endpoint, identity or content.
import {randomUUID} from 'node:crypto';
import {pilotHeaders} from '../identity/backend.mjs';
import assert from 'node:assert/strict';

if (process.argv.length !== 3 || process.argv[2] !== '--create-and-update-one-synthetic-record')
  throw Error('Requires explicit opt-in to create and update one persistent QA test record');
process.env.OV_ORCA_USER = 'qa-bot';
const uri = 'viking://~/memories/p26-' + randomUUID() + '.md';
const headers = {...pilotHeaders(), 'Content-Type':'application/json'};
async function request(path, data, status=200) {
  const url = new URL('/api/v1/'+path,'http://127.0.0.1:1934');
  if (!data) url.searchParams.set('uri',uri);
  const response = await fetch(url,{headers,redirect:'error',signal:AbortSignal.timeout(45000),
    ...(data && {method:'POST',body:JSON.stringify({uri,wait:true,resolve_conflicts:false,...data})})});
  assert.equal(response.status,status,path+' unexpected HTTP '+response.status);
  if (status===200) return (await response.json()).result;
}
const read = () => request('content/read');
const stat = () => request('fs/stat');
const first = 'P26 synthetic validation record. Revision 1.';
const second = 'P26 synthetic validation record. Revision 2.';
await request('fs/stat',null,404);
console.log('QA synthetic target',uri);
await request('content/write',{mode:'create',content:first});
const info=await stat();
assert.ok((await read()).trim()===first,'created content mismatch');
console.log('created and verified',Object.keys(info).filter(k=>/version|time/.test(k)));
const version=info.timestamp_version;
assert.ok(Number.isSafeInteger(version) && version>=0,'missing version');
await request('content/write',{mode:'replace',content:second,expected_timestamp_version:version});
assert.ok((await read()).trim()===second,'updated content mismatch');
console.log('updated and verified');
