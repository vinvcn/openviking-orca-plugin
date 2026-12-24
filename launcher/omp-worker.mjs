// Explicit project entry for Orca worker-start --agent omp. Install only in
// dedicated worker projects. The ACP command and account stay with Orca.
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

export default async function setupWorker(pi) {
  const env = process.env
  if (env.ORCA_STRUCTURED_SESSION !== '1' || !env.ORCA_AGENT_SESSION_ID ||
      env.OV_ORCA_USER || env.OV_ORCA_DISPATCH) return
  const entry = fileURLToPath(new URL('./start.mjs', import.meta.url))
  const plan = JSON.parse(execFileSync('node', [entry], {
    timeout: 3000, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore']
  }))
  if (plan.state !== 'bound' || plan.role !== 'worker' || !plan.root || !plan.dispatch ||
      !['qa-bot', 'fullstack-bot', 'code-bot', 'ops-bot'].includes(plan.user)) return
  Object.assign(env, {
    OV_ORCA_ROOT: plan.root, OV_ORCA_DISPATCH: plan.dispatch, OV_ORCA_USER: plan.user,
    OPENVIKING_URL: 'http://127.0.0.1:1934', OPENVIKING_HOOK_SOURCE: 'omp'
  })
  const { default: setup } = await import('./pi/index.ts')
  await setup(pi)
}
