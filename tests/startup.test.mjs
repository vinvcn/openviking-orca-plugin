import {choose} from '../launcher/plan.mjs'
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {setTimeout as sleep} from 'node:timers/promises'
const miss={state:'off',reason:'unmatched'},qa='qa-bot'
const main={state:'bound',role:'bot',user:qa,allowMemory:true}
const waiting={state:'pending',candidateUser:qa,dispatch:'D'}
const worker={...main,role:'worker',dispatch:'D'}
for(const [name,hint,sequence,want] of [
 ['ordinary',false,[miss],'off'],['main',false,[main],'bound'],['wrong role',true,[main],'off'],
 ['disabled',true,[{...miss,reason:'disabled'}],'off'],
 ['unrelated',true,[{...miss,reason:'no-unique-parent'}],'off'],
 ['incomplete',true,[{state:'pending',candidateUser:qa}],'off'],
 ['already ready',true,[worker],'bound'],
 ['delayed',true,[miss,miss,waiting],'pending'],
 ['race',true,[{...miss,reason:'changed'},worker],'bound'],
 ['no access on failure',true,[{...miss,reason:'unavailable'}],'off']
]){
 test(name,async()=>{let n=0;const r=await choose(async()=>sequence[n++],hint)
 assert.equal(r.state,want);assert.equal(n,sequence.length);assert(!r.allowMemory)
 if (want==='off')assert.equal(r.user,undefined)})
}
test('unmatched deadline',async()=>{
 let n=0;const time=performance.now()
 assert.equal((await choose(async()=>{n++;return miss},true)).state,'off')
 const ms=performance.now()-time
 console.log('missed registration',Math.round(ms),'ms',n,'lookups')
 assert(ms>=890&&ms<1200)
})
test('late answer cannot enable',async()=>{
 assert.equal((await choose(async()=>{await sleep(60);return worker},true,25)).state,'off')
})
