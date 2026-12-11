import test from "node:test";
import assert from "node:assert/strict";
import { callLimit, errorCode } from "../src/budget.ts";

test("eight pages have room for discovery and capped follow-up", () => {
  assert.equal(callLimit(8), 12);
  assert.equal(callLimit(2), 8);
});

test("deadline and transport failures retain distinct public codes", () => {
  const active = new AbortController();
  assert.equal(errorCode(new Error("Request timed out"), active.signal), "tool_timeout");
  assert.equal(errorCode(new Error("Connection closed"), active.signal), "mcp_tool_failed");
  active.abort();
  assert.equal(errorCode(new Error("Connection closed"), active.signal), "tool_timeout");
});
