import test from "node:test";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { resolveOrcaIdentity as resolve } from "../identity/orca-identity.mjs";
const [session, qa, dev, other] = Array.from({ length: 4 }, () => randomUUID());
const mapping = { 测试工程师: "qa-bot", 全栈工程师: "fullstack-bot" };
function fixture() {
  const w = {
    workerState: "ready",
    dispatchStatus: "dispatched",
    terminalState: "active",
    taskId: "t",
    dispatchId: "d",
    resource: { endpointIncarnation: "structured:" + session },
  };
  const d = {
    id: "d",
    status: "dispatched",
    assignee_orca_session_id: session,
    creator_dispatch_id: null,
    creator_orca_session_id: qa,
  };
  const bots = {
    测试工程师: [{ id: qa, closed: false }],
    全栈工程师: [{ id: dev, closed: false }],
  };
  const f = { w, d, bots, workers: [w], calls: 0, round: 0 };
  f.phase = (p) => {
    d.status = w.dispatchStatus = p;
    w.workerState = p === "pending" ? "starting" : "ready";
  };
  f.query = async (args) => {
    ++f.calls;
    if (args[0] === "bot") return { chats: bots[args.at(-1)] };
    if (args[1] === "dispatch-show") return { dispatch: d };
    if (!args.includes("--cursor")) f.step?.(++f.round);
    const i = Number(args[args.indexOf("--cursor") + 1]) || 0;
    const more = i + 1 < f.workers.length;
    return {
      workers: f.workers.slice(i, i + 1),
      page: { hasMore: more, nextCursor: more ? String(i + 1) : null },
    };
  };
  f.run = (o = {}) => resolve({ mapping, session, query: f.query, ...o });
  return f;
}
for (const [label, mutate, opts = {}] of [
  ["missing id", () => {}, { session: "" }],
  ["opt out", () => {}, { disabledSessions: [session] }],
  ["bad mapping", () => {}, { mapping: { 测试工程师: "fullstack-bot" } }],
  ["disabled parent", () => {}, { disabledSessions: [qa] }],
  ["nested", (f) => (f.d.creator_dispatch_id = "nested")],
  ["nonpilot", (f) => (f.d.creator_orca_session_id = other)],
  ["terminal coordinator", (f) => (f.d.creator_orca_session_id = null)],
  ["closed parent", (f) => (f.bots["测试工程师"][0].closed = true)],
  [
    "duplicate parents",
    (f) => f.bots["全栈工程师"].push({ id: qa, closed: false }),
  ],
  ["duplicate pages", (f) => f.workers.push(f.w)],
  [
    "bot worker collision",
    (f) => f.bots["测试工程师"].push({ id: session, closed: false }),
  ],
  ["stale dispatch", (f) => (f.d.id = "new")],
  ["wrong assignee", (f) => (f.d.assignee_orca_session_id = dev)],
  ["state change", (f) => (f.d.status = "pending")],
  ["settled", (f) => (f.d.status = "completed")],
  ["inactive", (f) => (f.w.terminalState = "released")],
  ["unmatched", (f) => (f.workers = [])],
  ["bad page", (f) => (f.query = async () => ({}))],
  [
    "cli failed",
    (f) =>
      (f.query = async () => {
        throw Error("private detail");
      }),
  ],
]) {
  test(label, async () => {
    const f = fixture();
    mutate(f);
    const r = await f.run(opts);
    assert.equal(r.state, "off");
    assert.equal(r.allowMemory, false);
    assert(!("user" in r));
    assert(!JSON.stringify(r).includes("private"));
    if (["missing id", "opt out", "bad mapping"].includes(label))
      assert.equal(f.calls, 0);
  });
}
test("both bot sessions", async () => {
  const f = fixture();
  for (const [id, u] of [
    [qa, "qa-bot"],
    [dev, "fullstack-bot"],
  ]) {
    assert.deepEqual(await f.run({ session: id }), {
      state: "bound",
      role: "bot",
      account: "orca",
      user: u,
      allowMemory: true,
    });
  }
});
test("worker on second page; no grant reuse", async () => {
  const f = fixture();
  f.workers.unshift({});
  f.d.creator_orca_session_id = dev;
  assert.equal((await f.run()).user, "fullstack-bot");
  f.d.status = "completed";
  assert.equal((await f.run()).allowMemory, false);
});
test("delivery changes without changing the verified Worker identity", async () => {
  const f = fixture();
  for (const phase of ["pending", "dispatched"]) {
    f.phase(phase);
    assert.deepEqual(await f.run({allowedRootSessions:[qa]}), {
      state:"bound",role:"worker",user:"qa-bot",account:"orca",
      allowMemory:true,root:qa,dispatch:"d",delivery:phase
    });
  }
});
for (const [label, change, opts] of [
  ["invalid task",f=>f.d.task_id="different"],
  ["wrong assignee",f=>f.d.assignee_orca_session_id=other],
  ["wrong dispatch",f=>f.d.id="other"],
  ["inactive terminal",f=>f.w.terminalState="released"],
  ["disabled parent",()=>{}, {disabledSessions:[qa]}],
  ["outside scope",()=>{}, {allowedRootSessions:[dev]}],
  ["missing parent",f=>f.bots["测试工程师"]=[]],
  ["invalid worker state",f=>f.w.workerState="failed"],
  ["nested dispatch",f=>f.d.creator_dispatch_id="other"],
]) test("pending denies "+label,async()=>{
  const f=fixture();f.phase("pending");change(f);
  assert.equal((await f.run(opts)).allowMemory,false);
});
test("legacy candidate cannot connect", async () => {
  const f = fixture();
  f.phase("pending");
  assert.deepEqual(await f.run({requireDelivery:true}), {
    state: "pending",
    candidateUser: "qa-bot",
    root: qa,
    dispatch: "d",
    allowMemory: false,
  });
});
test("registration then binding", async () => {
  const f = fixture();
  f.step = (n) => {
    f.workers = n === 1 ? [] : [f.w];
    f.phase(n < 3 ? "pending" : "dispatched");
  };
  const r = await f.run({ requireDelivery:true, waitForBinding: true });
  assert.equal(r.user, "qa-bot");
  assert.equal(r.allowMemory, true);
  assert.equal(f.round, 3);
});
for (const change of ["dispatch", "parent"])
  test("reject changed " + change, async () => {
    const f = fixture();
    f.step = (n) => {
      f.phase(n === 1 ? "pending" : "dispatched");
      if (n > 1) {
        if (change === "dispatch") f.w.dispatchId = f.d.id = "new";
        else f.d.creator_orca_session_id = dev;
      }
    };
    assert.equal(
      (await f.run({ requireDelivery:true, waitForBinding: true })).reason,
      "binding-changed",
    );
  });
test("bounded wait for pending", async () => {
  const f = fixture();
  f.phase("pending");
  assert.equal(
    (await f.run({ requireDelivery:true, waitForBinding: true, timeoutMs: 130 })).reason,
    "timeout",
  );
});
test("stalled CLI aborted", async () => {
  const f = fixture();
  let signal;
  f.query = (_, s) => {
    signal = s;
    return new Promise(() => {});
  };
  assert.equal((await f.run({ timeoutMs: 30 })).reason, "timeout");
  assert(signal.aborted);
});
test("P1E timing with synthetic QA parent; short timeout does not poison later lookup", async () => {
  const f = fixture(),
    start = performance.now();
  f.step = () =>
    f.phase(performance.now() - start < 5220 ? "pending" : "dispatched");
  const [short, long] = await Promise.all([
    f.run({ requireDelivery:true, waitForBinding: true }),
    f.run({ requireDelivery:true, waitForBinding: true, timeoutMs: 7000 }),
  ]);
  assert.equal(short.reason, "timeout");
  assert.equal(short.allowMemory, false);
  assert.equal(long.allowMemory, true);
  assert.equal(long.user, "qa-bot");
  assert.equal((await f.run()).state, "bound");
});
test("pilot scope follows only the selected parent", async () => {
  const f = fixture();
  const scope = { allowedRootSessions: [qa] };
  assert.equal((await f.run(scope)).role, "worker");
  assert.equal((await f.run({...scope, session: qa})).role, "bot");
  assert.equal((await f.run({...scope, session: dev})).state, "off");
  for (const roots of [[], [session], [dev], [null], null])
    assert.equal((await f.run({allowedRootSessions: roots})).state, "off");
  assert.equal((await f.run({...scope, disabledSessions: [qa]})).state, "off");
});

test("dynamic chat ownership follows both bots and excludes disabled parents", async () => {
  for (const [bot,user] of Object.entries(mapping)) {
    const f = fixture();
    f.bots[bot].push({id:other,closed:false});
    f.d.creator_orca_session_id = other;
    assert.equal((await f.run({session:other,allowedRootSessions:[qa,dev]})).state,"off");
    assert.equal((await f.run({session:other})).user,user);
    assert.equal((await f.run()).user,user);
    assert.equal((await f.run({disabledSessions:[other]})).state,"off");
    f.bots[bot].at(-1).closed = true;
    assert.equal((await f.run({session:other})).state,"off");
    assert.equal((await f.run()).state,"off");
  }
});

test("Orca group membership requires the full, exact session id", async () => {
  const f = fixture();
  const id = 'bot-group-member-' + other;
  f.bots.测试工程师.push({id,closed:false});
  f.d.creator_orca_session_id = id;
  assert.equal((await f.run({session:id})).user,'qa-bot');
  assert.equal((await f.run()).user,'qa-bot');
  assert.equal((await f.run({disabledSessions:[id]})).state,'off');
  for (const session of [other, 'bot-group-member-'+id, id+'/']) {
    assert.equal((await f.run({session,waitForBinding:false})).state,'off');
  }
});

test("code and ops require exact opt-in mappings, including direct workers", async () => {
  const extra = {"代码 Bot":"code-bot","运维 Bot":"ops-bot"};
  for (const [name,user] of Object.entries(extra)) {
    const f = fixture();
    for (const bot of Object.keys(extra)) f.bots[bot] = [];
    f.bots[name].push({id:other,closed:false});
    f.d.creator_orca_session_id = other;
    assert.equal((await f.run()).state,"off");
    const selected = {mapping:{...mapping,...extra}};
    assert.equal((await f.run({...selected,session:other})).user,user);
    assert.equal((await f.run(selected)).user,user);
    f.phase("pending");
    assert.equal((await f.run(selected)).user,user);
    assert.equal((await f.run({...selected,disabledSessions:[other]})).state,"off");
    assert.equal((await f.run({mapping:{[name]:"qa-bot"}})).state,"off");
  }
});
