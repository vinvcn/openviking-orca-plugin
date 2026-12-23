import {choose} from './plan.mjs';
import {inspect} from './hook/lib/binding.mjs';
const workerHint=process.env.ORCA_STRUCTURED_SESSION==='1' && !!process.env.ORCA_TERMINAL_HANDLE;
console.log(JSON.stringify(await choose(inspect,workerHint).catch(()=>({state:'off'}))));
