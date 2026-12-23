// In-memory policy exercise. No I/O. Identities come from the test harness.
const users = new Set(['qa-bot','fullstack-bot']);
function actor(id) {
  if (!id || id.state !== 'bound' || id.allowMemory !== true ||
      id.account !== 'orca' || !users.has(id.user) || !id.root ||
      !(id.role === 'bot' || (id.role === 'worker' && id.dispatch)))
    throw Error('inactive identity');
  return id.user;
}

export function syntheticMemory() {
  const records = new Map(), grants = new Map();
  const key = (owner,project) => JSON.stringify([owner,project]);
  const grant = (owner,root) => JSON.stringify([owner,root]);
  function control(id) {
    const user=actor(id);
    if (id.role !== 'bot') throw Error('owner bot required');
    return user;
  }
  return {
    enable(id,enabled) {
      const g=grant(control(id),id.root);
      if (enabled === true) grants.set(g,true);
      else grants.delete(g);
    },
    capture(id,message) {
      const owner=actor(id);
      if (!grants.has(grant(owner,id.root))) return 'off';
      // Only accept complete synthetic statements, never substrings or metadata.
      if (message?.role !== 'user' || typeof message.content !== 'string' ||
          Object.keys(message).length !== 2) return 'skipped';
      const match=/^合成验收项目(蓝杉|赤松)的(发布|回归)代号是([A-Z]{4}[0-9]{5})。请记住这个项目事实。$/u.exec(message.content);
      if (!match || (match[1]==='蓝杉') !== (match[2]==='发布')) return 'skipped';
      const k=key(owner,match[1]);
      const prior=records.get(k);
      if (prior) return prior.value === match[3] ? 'duplicate' : 'conflict';
      records.set(k,{value:match[3],shared:new Set()});
      return 'created';
    },
    share(id,project,recipient,allow) {
      const owner=control(id);
      const item=records.get(key(owner,project));
      if (!item || !users.has(recipient) || owner===recipient) throw Error('invalid share');
      if (allow===true) item.shared.add(recipient);
      else item.shared.delete(recipient);
    },
    read(id,owner,project) {
      const user=actor(id);
      const item=records.get(key(owner,project));
      if (user===owner || item?.shared.has(user)) return item?.value;
    }
  };
}
