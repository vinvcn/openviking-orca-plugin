// Test-only controlled worker registration and retrieval. Never contacts OpenViking.
import {existsSync, appendFileSync, readFileSync} from 'node:fs';
const file=name=>process.env.HOME+'/'+name;
export function pilotHeaders(){return {}}
export function pilotConfig(cfg){const baseUrl=readFileSync(file("url"),"utf8");return {...cfg,baseUrl,endpoint:baseUrl,mcpUrl:baseUrl+"/mcp",enabled:true,configured:true,autoCapture:false,autoRecall:false,mcpEnabled:true}}
export async function inspect(){
 if(process.env.ORCA_AGENT_SESSION_ID==="fixture-parent") return {state:"bound",role:"bot",user:"qa-bot",allowMemory:true,root:"fixture-parent"}
 const ready=existsSync(file('ready'))
 const status=ready ? {state:'bound',role:'worker',user:'qa-bot',allowMemory:true}
                    : {state:'pending',candidateUser:'qa-bot',allowMemory:false}
 return {...status,dispatch:'fixture-dispatch',root:'fixture-parent'}
}
const localFetch=globalThis.fetch;
globalThis.fetch=async (url,init)=>{
 if (String(url)===readFileSync(file("url"),"utf8")+"/mcp") {
   appendFileSync(file("backend"),"mcp\n")
   if (existsSync(file("ready"))) return localFetch(url,init)
 }
 if (!existsSync(file('ready')) || url!=='http://127.0.0.1:1934/api/v1/search/find')
   throw Error('unexpected request')
 const {query}=JSON.parse(init.body)
 appendFileSync(file('requested'),'find\n')
 const abstract=query.includes('蓝杉')?'蓝杉发布代号 TEST12345':'赤松回归代号 DEMO67890'
 return Response.json({result:{memories:[{abstract,uri:'viking://user/qa-bot/memories/fixture.md'}]}})
}
