import test from "node:test";
import assert from "node:assert/strict";
import {catalog, readable} from "../identity/catalog.mjs";

test("only the reviewed read-only schemas are exported and callable", () => {
  assert.deepEqual(catalog.map(t => t.name).sort(), [
    "download", "find", "glob", "grep", "health", "list", "read",
    "rule_search", "session_history", "tree",
  ]);
  for (const t of catalog) {
    assert.equal(t.annotations.readOnlyHint, true);
    assert.equal(t.inputSchema.type, "object");
    assert.ok(readable(t.name));
  }
  for (const name of ["search", "list_users", "list_groups", "get_acl", "set_acl",
    "privacy_tree", "privacy_resolve", "privacy_upsert", "find_mcp_tools",
    "invoke_mcp_tool", "write", "edit", "forget", "remember", "add_resource",
    "add_skill", "cancel_watch", "list_watches", "unknown", "__proto__", null]) {
    assert.equal(readable(name), false);
  }
});
