// Run once per matching turn. No user prompt, history or secret in argv.
import {readFileSync,openSync,closeSync,fstatSync,writeSync,constants as fs} from 'node:fs';
import {inspect, pilotHeaders} from './hook/lib/backend.mjs';

const projects = new Map([['蓝杉','发布'],['赤松','回归']]);
const hook = process.argv[2] === '--hook';
const started = performance.now();
const policyFile = new URL('../../policy.json', import.meta.url);
function trace(stage, count = 0) {
  let fd;
  try {
    const policy = JSON.parse(readFileSync(policyFile));
    if (policy.enabled !== true || policy.recallDiagnostics !== true ||
        !Array.isArray(policy.recallPilotRoots) || policy.recallPilotRoots.length !== 1 ||
        policy.recallPilotRoots[0] !== process.env.OV_RECALL_ROOT) return;
    fd = openSync(new URL('recall-trace.jsonl', policyFile),
      fs.O_APPEND | fs.O_CREAT | fs.O_WRONLY | fs.O_NOFOLLOW | fs.O_NONBLOCK, 0o600);
    const st = fstatSync(fd);
    if (!st.isFile() || st.uid !== process.getuid() || st.nlink !== 1 ||
        (st.mode & 0o077) || st.size >= 256*1024) return;
    writeSync(fd, JSON.stringify({pid:process.pid, hook, stage, count,
      ms:Math.round(performance.now()-started)})+'\n');
  } catch {
    // Optional telemetry must never affect delivery.
  } finally {
    if (fd !== undefined) try { closeSync(fd); } catch {}
  }
}
async function binding() {
  // UserPromptSubmit runs before the userMessage echo Orca needs for acceptance.
  // Never wait for that echo inside the hook. A later turn checks again.
  const id = await inspect(850);
  const state = id.state === 'off' ? id.reason : id.state;
  trace(['pending','bound','inactive','timeout','changed','unmatched','unavailable',
    'invalid-session','binding-changed','invalid-lineage','outside-pilot'].includes(state)
    ? state : 'denied');
  const dispatch = process.env.OV_ORCA_DISPATCH || '';
  if (id.state !== 'bound' || !id.allowMemory || id.user !== 'qa-bot' ||
      process.env.OV_ORCA_USER !== id.user || (dispatch
        ? id.role !== 'worker' || id.dispatch !== dispatch
        : id.role !== 'bot')) return;
  const policy = JSON.parse(readFileSync(new URL('../../policy.json', import.meta.url)));
  if (policy.enabled === true && Array.isArray(policy.recallPilotRoots) &&
      policy.recallPilotRoots.includes(id.root)) return id.root;
}
async function lookup(project) {
  const kind = projects.get(project);
  const response = await fetch('http://127.0.0.1:1934/api/v1/search/find', {
    method:'POST', redirect:'error', signal:AbortSignal.timeout(2000),
    headers:{...pilotHeaders(),'Content-Type':'application/json'},
    body:JSON.stringify({query:'合成验收项目'+project+'的'+kind+'代号',
      target_uri:'viking://~/memories',limit:5,read_content:true})
  });
  trace('http',response.status);
  if (!response.ok) return;
  const {result} = await response.json();
  const tags = new Set();
  for (const item of result.memories) {
    if (!item.uri?.startsWith('viking://user/qa-bot/memories/')) continue;
    for (const text of [item.abstract,item.content]) {
      if (typeof text !== 'string' || !text.includes(project) || !text.includes(kind)) continue;
      for (const tag of text.match(/\b[A-Z]{4}[0-9]{5}\b/g) || []) tags.add(tag);
    }
  }
  trace('tags',tags.size);
  if (tags.size === 1) return project+'的'+kind+'代号是'+[...tags][0];
}
async function recall() {
  trace('start');
  const prompt = hook ? JSON.parse(readFileSync(0,'utf8')).prompt : null;
  const names = [...projects.keys()].filter(name=>hook
    ? typeof prompt === 'string' && prompt.includes(name)
    : process.argv.slice(2).includes(name));
  trace('matched', names.length);
  if (!names.length) return;
  const root = await binding();
  if (!root) return;
  const results = (await Promise.all(names.map(lookup))).filter(Boolean);
  if (!results.length || await binding() !== root) return;
  trace('emit',results.length);
  const value = results.join('。');
  return hook ? JSON.stringify({hookSpecificOutput:{hookEventName:'UserPromptSubmit',
    additionalContext:'OpenViking 合成项目参考资料：'+value}}) : value;
}
try {
  process.stdout.write(await recall() || (process.argv[2] === '--hook' ? '{}' : ''));
} catch (error) {
  trace(error?.name === 'TimeoutError' ? 'lookup-timeout' : 'error');
  // A failed, stale or revoked query must not interrupt the turn.
}
