// P3 test adapter. Only synthetic identities and an ephemeral loopback mock.
import {existsSync,readFileSync} from 'node:fs';
import {join} from 'node:path';
import {resolveOrcaIdentity} from './orca-identity.mjs';
export function pilotHeaders(){return {}}
export async function inspect(timeoutMs=1500){
 const f=JSON.parse(readFileSync(process.env.P3_FIXTURE,'utf8'));
 const query=async args=> {
   if(args[0]==='bot')return {chats:f.chats[args.at(-1)]};
   if(args[1]==='worker-list')return {workers:f.workers,page:{hasMore:false}};
   if(args[1]==='dispatch-show')return {dispatch:f.dispatch};
   throw Error('unexpected query');
 };
 const id=await resolveOrcaIdentity({requireDelivery:existsSync(new URL("./legacy-config.mjs",import.meta.url)),timeoutMs,mapping:f.mapping,disabledSessions:f.disabled,query});
 if(id.role==='bot') id.root=process.env.ORCA_AGENT_SESSION_ID;
 return {...id,trial:f.trial};
}
export function pilotConfig(config){
 const owner=process.env.OV_ORCA_USER; if(!owner)throw Error('No candidate');
 const port=Number(process.env.P3_PORT);
 if(!Number.isInteger(port)||port<10240||port>65535)throw Error('mock only');
 const baseUrl='http://127.0.0.1:'+port;
 const dir=join(process.env.HOME,'p3',owner);
 return {...config,enabled:true,configured:true,baseUrl,endpoint:baseUrl,mcpUrl:baseUrl+'/mcp',
   apiKey:'',extraHeaders:{},authMode:'trusted',sendIdentityHeaders:true,
   user:owner,account:'orca',hookStateDir:join(dir,'hooks'),pendingDir:join(dir,'pending'),
   autoCapture:false,autoRecall:false,mcpEnabled:true,autoCommitOnCompact:false,sessionHistoryPointer:false,
   sealSecrets:false,takeoverEnabled:false,recallRewrite:'off',debug:false};
}
