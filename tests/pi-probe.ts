import setup from './pi-coding-agent-extension/index.ts'
import {appendFileSync,existsSync} from 'node:fs'
export default async function(api:any){
 const file=process.env.HOME+'/events'
 const log=(x:string)=>appendFileSync(file,x+'\n')
 await setup(new Proxy(api,{get(target,k){
 if(k==='registerTool')return (t:any)=>{
   const result=target.registerTool(t);log(t.name)
   if(['openviking_read','openviking_find'].includes(t.name)) void (async()=>{
     for(let i=0;i<5;i++){
      while(!existsSync(file+i))await new Promise(r=>setTimeout(r,30))
      const args=t.name==='openviking_find'
        ? {query:'synthetic fixture',target_uri:'viking://~/memories',limit:1}
        : {uri:'viking://~/memories/synthetic.md'}
      try{const r=await t.execute(t.name+i,args);log(JSON.stringify(r.content).includes('RESULT-qa-bot')?'match':'unexpected')}
      catch{log('denied')}
     }
   })()
   return result
 }
 return target[k]
 }}))
}
