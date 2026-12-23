// Narrow, time-limited trial. No free-form memory submission.
export function trialMessage(grant, identity, now = Date.now()) {
  if (!grant || !Number.isSafeInteger(grant.expiresAt) ||
      grant.expiresAt <= now || grant.expiresAt > now + 1800000 ||
      typeof grant.root !== 'string' || !grant.root || grant.root !== identity.root ||
      (identity.user ?? identity.candidateUser) !== 'qa-bot') return;
  const bot = identity.role === 'bot';
  if (!bot && identity.role !== 'worker' && identity.state !== 'pending') return;
  const tag = bot ? grant.botTag : grant.workerTag;
  if (typeof tag !== 'string' || !/^[A-Z]{4}[0-9]{5}$/.test(tag)) return;
  return bot ? '合成验收项目蓝杉的发布代号是' + tag + '。请记住这个项目事实。'
             : '合成验收项目赤松的回归代号是' + tag + '。请记住这个项目事实。';
}

export const remember = {
  name: 'remember',
  description: 'Submit one approved synthetic project fact for asynchronous extraction. Do not retry.',
  annotations: {readOnlyHint:false, destructiveHint:true, idempotentHint:false, openWorldHint:false},
  inputSchema: {type:'object',additionalProperties:false,required:['messages'],properties:{
    messages:{type:'array',minItems:1,maxItems:1,items:{
      type:'object',additionalProperties:false,required:['role','content'],
      properties:{role:{type:'string',enum:['user']},content:{type:'string'}}
    }}
  }}
};

export function matchesTrial(args, expected) {
  const messages = args?.messages;
  return Boolean(expected && Object.keys(args ?? {}).length === 1 &&
    Array.isArray(messages) && messages.length === 1 &&
    messages[0]?.role === 'user' && messages[0].content === expected &&
    Object.keys(messages[0]).length === 2);
}
