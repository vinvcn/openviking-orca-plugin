import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { readFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const exec = promisify(execFile);
const validSessionId = (x) =>
  typeof x === "string" &&
  /^(?:bot-group-member-)?[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(x);
const supported = new Map([
  ["代码 Bot", "code-bot"],
  ["运维 Bot", "ops-bot"],
  ["全栈工程师", "fullstack-bot"],
  ["测试工程师", "qa-bot"],
]);
export const supportedUser = user => [...supported.values()].includes(user);
const off = (reason) => ({ state: "off", allowMemory: false, reason });

export async function readMapping() {
  return JSON.parse(
    await readFile(
      join(homedir(), ".openviking", "orca-bridge", "bots.json"),
      "utf8",
    ),
  );
}
export async function orca(args, signal) {
  const cli =
    process.env.ORCA_CLI_COMMAND ||
    (process.env.ORCA_DEV_REPO_ROOT ? "orca-dev" : "orca-ide");
  const { stdout } = await exec(cli, [...args, "--json"], {
    env: {PATH:process.env.PATH,HOME:homedir(),LANG:"C.UTF-8",ORCA_USER_DATA_PATH:process.env.ORCA_USER_DATA_PATH},
    signal,
    maxBuffer: 8 * 1024 * 1024,
  });
  const data = JSON.parse(stdout);
  if (data.ok !== true || !data.result) throw Error("orca unavailable");
  return data.result;
}

async function workersFor(id, query) {
  const matches = [],
    seen = new Set();
  let cursor;
  do {
    const args = [
      "orchestration",
      "worker-list",
      "--terminal-state",
      "active",
      "--full",
    ];
    if (cursor) args.push("--cursor", cursor);
    const { workers, page } = await query(args);
    if (!Array.isArray(workers) || typeof page?.hasMore !== "boolean")
      throw Error();
    for (const w of workers) {
      if (w.resource?.endpointIncarnation === "structured:" + id)
        matches.push(w);
    }
    cursor = page.nextCursor;
    if (
      page.hasMore !== Boolean(cursor) ||
      seen.has(cursor) ||
      (cursor && typeof cursor !== "string")
    )
      throw Error();
    seen.add(cursor);
  } while (cursor);
  return matches;
}

async function snapshot(id, bots, disabled, roots, query) {
  const [workers, ...chats] = await Promise.all([
    workersFor(id, query),
    ...bots.map(async ([bot]) => {
      const { chats } = await query(["bot", "chats", "--bot", bot]);
      if (!Array.isArray(chats)) throw Error();
      return new Set(
        chats.filter((c) => c.closed === false && validSessionId(c.id)).map((c) => c.id),
      );
    }),
  ]);
  const owners = (sid) => bots.filter((_, i) => chats[i].has(sid));
  const main = owners(id);
  if (workers.length + main.length > 1) return off("ambiguous");
  if (main.length && roots && !roots.has(id)) return off("outside-pilot");
  if (main.length)
    return {
      state: "bound",
      allowMemory: true,
      role: "bot",
      account: "orca",
      user: main[0][1],
    };
  if (!workers.length) return off("unmatched");
  const [w] = workers;
  if (
    w.terminalState !== "active" ||
    typeof w.taskId !== "string" || !w.taskId.trim() ||
    typeof w.dispatchId !== "string" || !w.dispatchId.trim() ||
    !["pending", "dispatched"].includes(w.dispatchStatus)
  )
    return off("inactive");
  const { dispatch: d } = await query([
    "orchestration",
    "dispatch-show",
    "--task",
    w.taskId,
    "--full",
  ]);
  if (
    d.id !== w.dispatchId ||
    (d.task_id !== undefined && d.task_id !== w.taskId) ||
    d.assignee_orca_session_id !== id ||
    d.creator_dispatch_id !== null ||
    !validSessionId(d.creator_orca_session_id)
  )
    return off("invalid-lineage");
  if (disabled.has(d.creator_orca_session_id)) return off("disabled-parent");
  if (roots && !roots.has(d.creator_orca_session_id)) return off("outside-pilot");
  const parents = owners(d.creator_orca_session_id);
  if (parents.length !== 1) return off("no-unique-parent");
  if (d.status !== w.dispatchStatus) return off("changed");
  const user = parents[0][1];
  // Delivery is independent of the verified parent/assignee relationship.
  if (!((d.status === "pending" && w.workerState === "starting") ||
        (d.status === "dispatched" && w.workerState === "ready")))
    return off("inactive");
  return {
    state: "bound",
    allowMemory: true,
    role: "worker",
    delivery: d.status,
    account: "orca",
    user,
    dispatch: d.id,
    root: d.creator_orca_session_id,
  };
}

// Call again before every actual operation. No credentials or cached grants.
export async function resolveOrcaIdentity({
  session = process.env.ORCA_AGENT_SESSION_ID,
  disabledSessions = [],
  allowedRootSessions,
  timeoutMs = 1500,
  waitForBinding = false,
  requireDelivery = false,
  query = orca,
  mapping,
} = {}) {
  if (!validSessionId(session)) return off("invalid-session");
  if (!Array.isArray(disabledSessions) || !disabledSessions.every(validSessionId))
    return off("policy");
  if (allowedRootSessions !== undefined && (!Array.isArray(allowedRootSessions) || !allowedRootSessions.every(validSessionId))) return off("policy");
  const roots = allowedRootSessions && new Set(allowedRootSessions);
  const disabled = new Set(disabledSessions);
  if (disabled.has(session)) return off("disabled");
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 30000)
    return off("budget");
  const controller = new AbortController(),
    { signal } = controller;
  const until = performance.now() + timeoutMs;
  let timer;
  const deadline = new Promise((resolve) => {
    timer = setTimeout(() => {
      resolve(off("timeout"));
      controller.abort();
    }, timeoutMs);
  });
  const run = async () => {
    const bots = Object.entries(mapping ?? (await readMapping()));
    if (
      !bots.length ||
      bots.some(([b, u]) => !supported.has(b) || supported.get(b) !== u)
    )
      return off("mapping");
    let candidate;
    for (;;) {
      signal.throwIfAborted();
      const identity = await snapshot(session, bots, disabled, roots, (args) =>
        query(args, signal),
      );
      // Keep the legacy read-only pilot's delivery gate outside identity resolution.
      const r = requireDelivery && identity.delivery === "pending"
        ? {state:"pending",allowMemory:false,candidateUser:identity.user,
           dispatch:identity.dispatch,root:identity.root}
        : identity;
      if (performance.now() >= until) return off("timeout");
      if (
        candidate &&
        (candidate.dispatch !== r.dispatch ||
          candidate.root !== r.root ||
          candidate.candidateUser !== (r.user ?? r.candidateUser))
      )
        return off("binding-changed");
      if (
        !waitForBinding ||
        !(r.state === "pending" || r.reason === "unmatched")
      )
        return r;
      if (r.state === "pending") candidate = r;
      await sleep(100, undefined, { signal });
    }
  };
  try {
    return await Promise.race([run(), deadline]);
  } catch {
    return off(signal.aborted ? "timeout" : "unavailable");
  } finally {
    clearTimeout(timer);
    controller.abort();
  }
}
