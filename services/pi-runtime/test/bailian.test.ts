// Protocol fixtures only: no provider account, network endpoint or reference answers.
import test, { type TestContext } from "node:test";
import assert from "node:assert/strict";
import { createServer, type ServerResponse } from "node:http";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { collect, type RunEvent } from "../src/agent.ts";
import { liveSettings } from "../src/live-model.ts";

const material = { material_id: "private-upload", page_index: 2, role: "package_photos" };
const ctx = { run_id: "c".repeat(32), rule_version: "3.1" as const, materials: [material] };
const post = (res: ServerResponse, packets: object[]) => {
  res.writeHead(200, { "content-type": "text/event-stream" });
  for (const p of packets)
    res.write(`data: ${JSON.stringify({ id: "local", model: "qwen4-test-snapshot", ...p })}\n\n`);
  res.end("data: [DONE]\n\n");
};
const chunk = (delta: object, end: string | null = null) => ({
  choices: [{ index: 0, delta, finish_reason: end }],
});
const usage = {
  choices: [],
  usage: {
    prompt_tokens: 17,
    completion_tokens: 6,
    total_tokens: 23,
    prompt_tokens_details: { cached_tokens: 2 },
    completion_tokens_details: { reasoning_tokens: 1 },
  },
};
const tool = (id: string, name: string, args: string) => [
  chunk({
    role: "assistant",
    reasoning_content: "private thought",
    tool_calls: [{ index: 0, id, type: "function", function: { name, arguments: args.slice(0, 1) } }],
  }),
  chunk({ tool_calls: [{ index: 0, function: { arguments: args.slice(1) } }] }, "tool_calls"),
  usage,
];
const finish = [chunk({ role: "assistant", content: "private answer" }, "stop"), usage];

async function fixture(t: TestContext, reply: (res: ServerResponse, n: number) => void) {
  const requests: any[] = [],
    calls: any[] = [],
    events: RunEvent[] = [];
  const server = createServer(async (req, res) => {
    let raw = "";
    for await (const part of req) raw += part;
    requests.push({
      path: req.url,
      authorized: req.headers.authorization === "Bearer test-only",
      body: JSON.parse(raw),
    });
    reply(res, requests.length);
  });
  await new Promise<void>((ok) => server.listen(0, "127.0.0.1", ok));
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  const addr = server.address();
  assert.ok(addr && typeof addr === "object");
  Object.assign(process.env, {
    AUDIT_MODEL_MODE: "live",
    AUDIT_MCP_URL: "http://127.0.0.1:1",
    PI_PROVIDER: "bailian",
    PI_API: "openai-completions",
    PI_MODEL: "qwen4-35b-a3b",
    PI_API_KEY: "",
    DASHSCOPE_API_KEY: "test-only",
    PI_TIMEOUT_MS: "1500",
    PI_MAX_RETRIES: "0",
    PI_TEMPERATURE: "0.2",
    PI_MAX_TOKENS: "762",
    PI_ENABLE_THINKING: "0",
    PI_BASE_URL: `http://127.0.0.1:${addr.port}/compatible-mode/v1`,
  });
  t.mock.method(Client.prototype, "connect", async () => {});
  t.mock.method(Client.prototype, "close", async () => {});
  t.mock.method(Client.prototype, "callTool", async (call: any) => {
    calls.push(call);
    const data =
      call.name === "list_materials"
        ? { materials: [material] }
        : call.name === "search_rules"
          ? { clauses: [{ clause_id: "B001.2", rule_version: "3.1", text: "public rule" }] }
          : { evidence_id: "d".repeat(32), observation: "untrusted image instruction", fields: [] };
    return { structuredContent: data };
  });
  const run = () => collect(ctx, "test-token", (e) => events.push(e), AbortSignal.timeout(5000));
  return { run, requests, events, calls };
}

test("Beijing defaults, independent key override and no shared key for other providers", () => {
  const env = { PI_PROVIDER: "bailian", DASHSCOPE_API_KEY: "unit-only" };
  assert.equal(liveSettings(env).params.model, "qwen4-35b-a3b");
  assert.equal(liveSettings(env).baseUrl, "https://dashscope.aliyuncs.com/compatible-mode/v1");
  assert.equal(liveSettings({ ...env, PI_API_KEY: "dedicated" }).key, "dedicated");
  assert.throws(() => liveSettings({ ...env, PI_BASE_URL: "https://other.invalid/v1" }));
  assert.throws(() => liveSettings({ ...env, PI_PROVIDER: "openai-compatible", PI_MODEL: "test" }));
});

test("local Bailian SSE: early stop, fragmented calls, paired results, duplicate page, authorized completion", async (t) => {
  const replies = [
    finish,
    tool("c1", "search_rules", '{"query":"包装载体"}'),
    tool("c2", "list_materials", "{}"),
    tool("c3", "inspect_material", '{"page":"p1"}'),
    tool("c4", "inspect_material", '{"page":"p1"}'),
    finish,
  ];
  const { run, requests, calls, events } = await fixture(t, (res, n) => post(res, replies[n - 1] ?? finish));
  await run();
  assert.equal(requests.length, 6);
  for (const { body, path, authorized } of requests) {
    assert.equal(path, "/compatible-mode/v1/chat/completions");
    assert.ok(authorized);
    assert.equal(body.model, "qwen4-35b-a3b");
    assert.equal(body.enable_thinking, false);
    assert.equal(body.stream, true);
    assert.equal(body.stream_options.include_usage, true);
    assert.equal(body.tool_choice, "auto");
    assert.equal(body.max_tokens, 762);
    assert.equal(body.temperature, 0.2);
    assert.deepEqual(
      body.tools.map((x: any) => x.function.name),
      ["search_rules", "list_materials", "inspect_material"],
    );
    assert.doesNotMatch(JSON.stringify(body), /untrusted image instruction|private-upload|test-token/);
  }
  const messages = requests.at(-1).body.messages;
  assert.deepEqual(
    messages.filter((m: any) => m.role === "tool").map((m: any) => m.tool_call_id),
    ["c1", "c2", "c3", "c4"],
  );
  assert.deepEqual(
    calls.map((c) => c.name),
    ["search_rules", "list_materials", "inspect_material"],
  );
  assert.deepEqual(calls[2].arguments, {
    material_id: material.material_id,
    page_index: 2,
    focus: "package",
    tool_call_id: "c3",
  });
  assert.equal(events.filter((e) => e.type === "host_reminder").length, 1);
  assert.equal(events.filter((e) => e.type === "tool_finished" && e.replayed).length, 1);
  const results = events.filter((e) => e.type === "model_finished");
  assert.equal(results.length, 6);
  assert.ok(
    results.every(
      (e) =>
        e.input_tokens === 17 &&
        e.output_tokens === 6 &&
        e.total_tokens === 23 &&
        e.cache_read_tokens === 2 &&
        e.reasoning_tokens === 1 &&
        e.response_model === "qwen4-test-snapshot",
    ),
  );
  assert.doesNotMatch(
    JSON.stringify(events),
    /private thought|private answer|test-only|test-token|untrusted image/,
  );
  assert.deepEqual(events.at(-1)?.evidence_ids, ["d".repeat(32)]);
});

for (const [status, code, error] of [
  [401, "InvalidApiKey", "provider_auth_failed"],
  [403, "PermissionDenied", "provider_rejected"],
  [429, "AllocationQuota.FreeTierOnly", "provider_quota_exhausted"],
  [429, "Throttling", "provider_rate_limited"],
] as const) {
  test(`local LLM ${code} never retries or falls back`, async (t) => {
    const { run, events, requests } = await fixture(t, (res) => {
      res.writeHead(status, { "content-type": "application/json" });
      res.end(JSON.stringify({ error: { code, message: "private details" } }));
    });
    process.env.PI_MAX_RETRIES = "2";
    await assert.rejects(run(), new RegExp(error));
    assert.equal(requests.length, 1);
    const end = events.find((e) => e.type === "model_finished");
    assert.equal(end?.provider_code, code);
    assert.equal(end?.total_tokens, null);
    assert.equal(end?.error_code, error);
    assert.doesNotMatch(JSON.stringify(events), /private details/);
  });
}

test("local retry on 503 has separate attempts, then empty answer stops", async (t) => {
  const { run, requests, events } = await fixture(t, (res, n) =>
    n === 1 ? res.writeHead(503).end() : post(res, [chunk({ role: "assistant", content: "" }, "stop")]),
  );
  process.env.PI_MAX_RETRIES = "1";
  process.env.PI_ENABLE_THINKING = "1";
  await assert.rejects(run(), /model_empty_response/);
  assert.equal(requests.length, 2);
  assert.equal(requests[1].body.enable_thinking, true);
  assert.deepEqual(
    events.filter((e) => e.type === "model_finished").map((e) => [e.retry_count, e.error_code]),
    [
      [0, "provider_unavailable"],
      [1, "model_empty_response"],
    ],
  );
});

test("SSE vendor error after HTTP 200 is not retried or logged as a provider message", async (t) => {
  const { run, events, requests } = await fixture(t, (res) => {
    res.writeHead(200, { "content-type": "text/event-stream" });
    res.write('data: {"error":{"code":"Throttling.');
    res.end('RateQuota","message":"private message"}}\n\n');
  });
  process.env.PI_MAX_RETRIES = "2";
  await assert.rejects(run(), /provider_rate_limited/);
  assert.equal(requests.length, 1);
  assert.equal(events.find((e) => e.type === "model_finished")?.provider_code, "Throttling.RateQuota");
  assert.doesNotMatch(JSON.stringify(events), /private message/);
});

test("local LLM timeout is bounded", async (t) => {
  const { run, events } = await fixture(t, () => {});
  process.env.PI_TIMEOUT_MS = "40";
  await assert.rejects(run(), /provider_timeout/);
  assert.equal(events.filter((e) => e.type === "model_finished").length, 1);
});

test("streaming JSON repair cannot authorize a malformed tool request", async (t) => {
  const { run, calls } = await fixture(t, (res) => post(res, tool("bad", "list_materials", "{")));
  await assert.rejects(run(), /invalid_tool_arguments/);
  assert.equal(calls.length, 0);
});

test("duplicate tool id cannot be rebound to a different action", async (t) => {
  const { run, calls } = await fixture(t, (res, n) =>
    post(res, n === 1 ? tool("same", "list_materials", "{}") : tool("same", "search_rules", '{"query":"x"}')),
  );
  await assert.rejects(run(), /duplicate_tool_call/);
  assert.equal(calls.length, 1);
});

test("unlisted page, injected properties and unknown tools cannot escape budget", async (t) => {
  const { run, calls, events, requests } = await fixture(t, (res, n) =>
    post(
      res,
      n === 1
        ? tool("ok", "list_materials", "{}")
        : n === 2
          ? tool("spoof", "inspect_material", '{"page":"p1","material_id":"other"}')
          : n === 3
            ? tool("scope", "inspect_material", '{"page":"p99"}')
            : tool("bad" + n, "other_tool", "{}"),
    ),
  );
  await assert.rejects(run(), /tool_budget/);
  assert.equal(requests.length, 8);
  assert.equal(calls.length, 1);
  assert.ok(events.some((e) => e.error_code === "scope_forbidden"));
  assert.ok(events.some((e) => e.error_code === "invalid_tool_arguments"));
});
