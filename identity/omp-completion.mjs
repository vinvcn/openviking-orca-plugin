// OMP may execute a streamed tool call before persisting its assistant entry.
function completion(block) {
  const command = block?.arguments?.command;
  return block?.type === 'toolCall' && block.name === 'bash' && block.id &&
    typeof command === 'string' && /\borchestration\s+send\b/.test(command) &&
    /--type(?:=|\s+)["']?worker_done\b/.test(command);
}

function callOf(message) {
  if (message?.role === 'assistant' && Array.isArray(message.content))
    return message.content.find(completion);
}

// Read only a simple Orca invocation. Never run the command or expand a shell
// expression. Unrecognized syntax leaves the original structured tool intact.
function literalReport(command) {
  const word = /(?:'([^']*)'|"([^"$`\\]*)"|([\w.:/@+-]+))(?=[ \t]|$)[ \t]*/y;
  const argv = [];
  while (word.lastIndex < command.length) {
    const match = word.exec(command);
    if (!match) return;
    argv.push(match[1] ?? match[2] ?? match[3]);
  }
  if (!/^(?:.*\/)?orca(?:-ide|-dev)?$/.test(argv[0]) ||
      argv[1] !== 'orchestration' || argv[2] !== 'send') return;
  const options = new Map();
  for (let i = 3; i < argv.length; i += 2) {
    const key = argv[i];
    if (!key.startsWith('--') || !argv[i+1] || options.has(key)) return;
    options.set(key, argv[i+1]);
  }
  if (options.get('--type') === 'worker_done' &&
      options.get('--dispatch-id') === process.env.OV_ORCA_DISPATCH)
    return options.get('--body');
}

// Use one capture cursor key for both the streamed and persisted versions.
// Do not modify Pi's branch IDs used for navigation or compaction.
export function completionBranch(branch) {
  if (!process.env.OV_ORCA_DISPATCH || !Array.isArray(branch)) return branch;
  return branch.map(entry => {
    const call = callOf(entry.message);
    if (!call) return entry;
    const {message} = entry;
    const text = message.content.some(p => p.type === 'text' && p.text?.trim())
      ? undefined : literalReport(call.arguments.command);
    const report = text ? {...message, content:[{type:'text',text}, ...message.content]} : message;
    return {...entry, id:'orca-report-' + call.id, message:report};
  });
}

export function watchCompletion(pi, flush) {
  if (!process.env.OV_ORCA_DISPATCH) return;
  let message;
  const reset = () => { message = undefined; };
  pi.on('message_start', reset);
  pi.on('agent_end', reset);
  pi.on('message_update', event => {
    if (event.message?.role === 'assistant') message = event.message;
  });
  pi.on('tool_call', async (event, ctx) => {
    const call = {type: 'toolCall', id: event.toolCallId, name: event.toolName,
      arguments: event.input ?? event.args};
    if (!completion(call)) return;
    const branch = ctx.sessionManager.getBranch();
    const live = message;
    reset();
    if (branch.some(entry => callOf(entry.message)?.id === call.id))
      return flush(branch, ctx);
    const content = callOf(live)?.id === call.id
      ? live.content.filter(part => part.type === 'text').map(({text}) => ({type:'text', text}))
      : [];
    // Keep the real report tool call, including when there was no prose.
    content.push(call);
    await flush([...branch, {type:'message', id:'orca-report-' + call.id,
      message:{role:'assistant', content}}], ctx);
  });
}
