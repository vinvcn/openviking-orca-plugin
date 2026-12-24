import {readFileSync, lstatSync} from 'node:fs';
import {homedir} from 'node:os';
import {join} from 'node:path';
import {existsSync} from 'node:fs';
const legacy=existsSync(new URL('./legacy-config.mjs',import.meta.url))
  ? await import('./legacy-config.mjs') : null;
import {resolveOrcaIdentity,supportedUser} from './orca-identity.mjs';
const base=join(homedir(),'.openviking','orca-bridge');
const baseUrl='http://127.0.0.1:1934';
export async function inspect(timeoutMs=1500){
 const policy=JSON.parse(readFileSync(new URL('../../../../policy.json',import.meta.url),'utf8'));
 if(policy.enabled!==true || !Array.isArray(policy.allowedRootSessions) || !policy.allowedRootSessions.length || !policy.bots || !Array.isArray(policy.disabledSessions))return {state:'off'};
 if(legacy && Object.values(policy.bots).some(u=>!['qa-bot','fullstack-bot'].includes(u)))return {state:'off'};
 const allChats = !legacy && policy.allMappedBotChats === true;
 const result=await resolveOrcaIdentity({requireDelivery:!!legacy,mapping:policy.bots,allowedRootSessions:allChats ? undefined : policy.allowedRootSessions,disabledSessions:policy.disabledSessions,timeoutMs});
 if (result.role==='bot') result.root=process.env.ORCA_AGENT_SESSION_ID;
 const trial = legacy?.trialMessage(policy.rememberPilot, result);
 return trial ? {...result, trial} : result;
}
function owner(){
 const user=process.env.OV_ORCA_USER;
 if(!supportedUser(user))throw Error('Invalid binding');
 return user;
}
export function pilotHeaders(){
 const file=join(base,'credentials',owner()+'.key');
 const st=lstatSync(file);
 if(!st.isFile()||st.uid!==process.getuid()||(st.mode&0o077))throw Error('Invalid credential permissions');
 const value=readFileSync(file,'utf8').trim();
 if(!value)throw Error('Missing credential');
 return {'X-API-Key':value};
}
export function pilotConfig(config){
 const user=owner(),dir=join(homedir(),'.openviking','orca-plugin',user);
 const connection={baseUrl,endpoint:baseUrl,mcpUrl:baseUrl+'/mcp',
   apiKey:'',extraHeaders:{},sendIdentityHeaders:false,user,userId:user,account:'orca',accountId:'orca',
   hookStateDir:join(dir,'hooks'),pendingDir:join(dir,'pending')};
 const mapped={...config,...connection,configured:true};
 if(!legacy && process.env.OV_ORCA_DISPATCH && mapped.commitIdleSeconds > 0){
   const {workerIdleSeconds}=JSON.parse(readFileSync(new URL('../../../../policy.json',import.meta.url),'utf8'));
   if(Number.isInteger(workerIdleSeconds) && workerIdleSeconds>=300 && workerIdleSeconds<=604800)
     mapped.commitIdleSeconds=workerIdleSeconds;
 }
 return legacy ? legacy.readOnlyConfig(mapped) : mapped;
}
