import setup from './pi-coding-agent-extension/index.ts'
import {appendFileSync} from 'node:fs'

export default async function probe(api:any) {
  const log = (s:string) => appendFileSync(process.env.HOME+'/events', s+'\n')
  let turns = 0
  api.on('agent_end', (_event:any,ctx:any) => {
    if (++turns !== 2) return
    setTimeout(async () => {
      try { await ctx.compact('Summarize the synthetic test.'); log('compact complete') }
      catch (err) { log('compact rejected '+String(err).slice(0,100)) }
    },250)
  })
  await setup(new Proxy(api, {get(target, key) {
    if (key !== 'on') return target[key]
    return (name:string, handler:any) => target.on(name, async (...args:any[]) => {
      log(name+' begin')
      try {
        const answer = await handler(...args)
        log(name+' ok')
        return answer
      } catch (error) {
        log(name+' failed')
        throw error
      }
    })
  }}))
}
