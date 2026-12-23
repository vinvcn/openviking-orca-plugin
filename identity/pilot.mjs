import {eligible,admit,currentTrial} from './binding.mjs';
export {eligible,admit,memoryInstructions,inspect,pilotHeaders,pilotConfig} from './binding.mjs';
import {catalog,readable} from './catalog.mjs';
import {remember,matchesTrial} from './remember.mjs';
export {readable};
let submitted=false;
export async function toolsForSession(){
 if(!(await eligible())) return [];
 return currentTrial() && !submitted ? [...catalog,remember] : catalog;
}
export async function authorize(name,args,consume=false){
 if(!(await admit())) return false;
 if(readable(name)) return true;
 if(name!=='remember'||submitted||!matchesTrial(args,currentTrial())) return false;
 if(consume) submitted=true;
 return true;
}
