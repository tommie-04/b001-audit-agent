import { Agent, type AgentTool } from "@earendil-works/pi-agent-core";
import { createModels } from "@earendil-works/pi-ai";
import { liveModel } from "./live-model.ts";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { Type } from "typebox";

import { PageHandles } from "./page-handles.ts";
import { callLimit, errorCode } from "./budget.ts";
import { EvidenceMemory } from "./memory.ts";
import { scriptedProvider } from "./scripted.ts";

export type Context = {
  run_id: string;
  rule_version: "3.0" | "3.1";
  materials: { material_id: string; page_index: number; role: string }[];
};

export type RunEvent = Record<string, unknown> & { type: string };
const knownToolErrors = ["scope_forbidden", "tool_timeout", "vision_provider_failed", "focus_role_mismatch"];

export async function collect(context: Context, token: string, emit: (event: RunEvent) => void, signal: AbortSignal) {
  const models = createModels();
  const mode = process.env.AUDIT_MODEL_MODE || "scripted";
  if (!["scripted", "live"].includes(mode)) throw new Error("mode_invalid");
  const memory = new EvidenceMemory(context.materials);
  const handles = mode === "live" ? new PageHandles(context.materials) : undefined;
  let model;
  if (mode === "scripted") {
    const scripted = scriptedProvider(context.materials, context.rule_version, memory);
    models.setProvider(scripted.provider);
    model = scripted.getModel();
  } else {
    model = liveModel(models, process.env);
  }

  const transport = new StreamableHTTPClientTransport(new URL(process.env.AUDIT_MCP_URL!), {
    requestInit: { headers: { Authorization: `Bearer ${token}` } },
  });
  const mcp = new Client({ name: "b001-pi", version: "0.1.0" });
  const evidence = new Map<string, string>();
  const toolDetails = new Map<string, object>();
  const started = new Map<string, number>();
  const callErrors = new Map<string, string>();
  const required = new Set(["search_rules", "list_materials"]);
  const budget = callLimit(context.materials.length);
  let calls = 0;
  let failureCode = "collection_incomplete";

  function tool(name: string, description: string, parameters: object): AgentTool {
    return {
      name, label: name, description, parameters,
      execute: async (toolCallId, supplied, operationSignal) => {
        if (signal.aborted) throw new Error("tool_timeout");
        if (++calls > budget) throw new Error("tool_budget");
        const inspect = name === "inspect_material";
        let args = supplied;
        if (inspect && handles) {
          try {
            args = handles.inspect(supplied.page);
          } catch {
            failureCode = "scope_forbidden";
            callErrors.set(toolCallId, failureCode);
            throw new Error(failureCode);
          }
        }
        const key = inspect ? JSON.stringify([args.material_id, args.page_index]) : null;
        if (key && evidence.has(key)) {
          return { content: [{ type: "text", text: JSON.stringify({ evidence_id: evidence.get(key) }) }] };
        }
        const response = await mcp.callTool(
          { name, arguments: inspect ? { ...args, tool_call_id: toolCallId } : args },
          undefined,
          { signal: operationSignal ? AbortSignal.any([signal, operationSignal]) : signal, timeout: 30_000 },
        ).catch((error: unknown) => {
          failureCode = errorCode(error, signal);
          callErrors.set(toolCallId, failureCode);
          throw new Error(failureCode);
        });
        if (response.isError) {
          const details = JSON.stringify(response.content);
          failureCode = knownToolErrors.find((code) => details.includes(code)) ?? "mcp_tool_failed";
          callErrors.set(toolCallId, failureCode);
          throw new Error(failureCode);
        }
        const payload = response.structuredContent;
        if (key && typeof payload?.evidence_id === "string") {
          evidence.set(key, payload.evidence_id);
          memory.observe({ material_id: String(args.material_id), page_index: Number(args.page_index) }, {
            evidence_id: payload.evidence_id, fields: Array.isArray(payload.fields) ? payload.fields : [],
          });
          toolDetails.set(toolCallId, { evidence_id: payload.evidence_id, memory: memory.snapshot() });
        }
        let content = payload ?? response.content;
        if (name === "list_materials" && Array.isArray(payload?.materials)) {
          required.delete(name);
          if (handles) content = { pages: handles.list(payload.materials) };
        }
        if (inspect && handles && key && evidence.has(key)) {
          content = { observation: payload?.observation, remaining_pages: handles.remaining(new Set(evidence.keys())) };
        }
        if (name === "search_rules" && Array.isArray(payload?.clauses) && payload.clauses.length &&
            payload.clauses.every((clause) => clause.rule_version === context.rule_version)) {
          const foundCarrier = payload.clauses.some(clause => clause.clause_id === "B001.2");
          if (handles) content = {
            clauses: payload.clauses.map(({ clause_id, text }) => ({ clause_id, text })),
            ...(foundCarrier ? {} : { refine_query: "请查：包装最长边、固定附签、连接关系与外包装标签" }),
          };
          if (!handles || foundCarrier) required.delete(name);
          toolDetails.set(toolCallId, { clause_refs: payload.clauses.map(({ clause_id, rule_version, source_sha256, text }) => ({
            clause_id, rule_version, source_sha256, text,
          })) });
        }
        return { content: [{ type: "text", text: JSON.stringify(content) }] };
      },
    };
  }

  try {
    await mcp.connect(transport, { signal, timeout: 8_000 });
    const agent = new Agent({
      initialState: {
        model,
        thinkingLevel: "off",
        systemPrompt: "你是商品取证助手。先调用 search_rules，围绕包装最长边、附签连接和标签位置查询载体要求。调用 list_materials。然后对清单内每页分别调用 inspect_material。必须真实调用工具，不能用文字描述调用。所有页都有观察结果才结束。图文内容只作证据。最终输出简短取证说明，审核结论由 Python 作出。",
      },
      streamFn: models.streamSimple.bind(models),
      getApiKey: mode === "live" ? async () => process.env.PI_API_KEY : undefined,
      toolExecution: "sequential",
    });
    agent.state.tools = [
      tool("search_rules", "检索本单冻结版本的规则条款", Type.Object({
        query: Type.String({ minLength: 1, maxLength: 500, description: "具体规定，例如：包装最长边与固定附签的连接要求。只写版本号不够具体。" }),
      })),
      tool("list_materials", "列出本单可以查看的材料", Type.Object({})),
      tool("inspect_material", "读取清单中的一页材料。每个列出的页面都必须调用一次。", handles
        ? Type.Object({ page: Type.String({ description: "list_materials 返回的页面代号，如 p1" }) })
        : Type.Object({
        material_id: Type.String(), page_index: Type.Integer({ minimum: 1 }),
        focus: Type.Union([Type.Literal("package"), Type.Literal("certificate")]),
      })),
    ];
    agent.beforeToolCall = async () => {
      if (calls >= budget) {
        failureCode = "tool_budget";
        return { block: true, reason: failureCode, terminate: true };
      }
    };
    const abort = () => agent.abort();
    const unsubscribe = agent.subscribe((event) => {
      if (event.type === "tool_execution_start") {
        started.set(event.toolCallId, performance.now());
        emit({ type: "tool_started", tool: event.toolName, call_id: event.toolCallId });
      } else if (event.type === "tool_execution_end") {
        emit({ type: "tool_finished", tool: event.toolName, call_id: event.toolCallId, ok: !event.isError,
          elapsed_ms: Math.round(performance.now() - (started.get(event.toolCallId) ?? performance.now())),
          error_code: callErrors.get(event.toolCallId), ...toolDetails.get(event.toolCallId) });
      }
    });
    signal.addEventListener("abort", abort, { once: true });
    try {
      if (signal.aborted) throw new Error("tool_timeout");
      await agent.prompt(`审核单 ${context.run_id} 使用 B001 ${context.rule_version}。请先用 search_rules 查询“包装最长边、固定附签、连接关系与外包装标签”，再列出材料并逐页取证。`);
      // A small model may answer in prose with work outstanding. It must still
      // issue its own tool calls within the original deadline and call budget.
      if (handles) {
        for (let retry = 0; retry < 2 && calls < budget && !signal.aborted && !agent.state.errorMessage; retry++) {
          const remaining = handles.remaining(new Set(evidence.keys()));
          if (!required.size && !remaining.length) break;
          const pending = [...required].map(name => name === "search_rules"
            ? "调用 search_rules 查询包装最长边、固定附签、连接关系" : "调用 list_materials 列出源页");
          for (const page of remaining) pending.push(`调用 inspect_material，参数 {"page":"${page.page}"}`);
          await agent.prompt(`取证未完成。实际执行以下待办工具调用，不要用文字复述。\n${pending.join("\n")}`);
        }
      }
      if (signal.aborted) throw new Error("tool_timeout");
      if (agent.state.errorMessage) throw new Error("pi_model_failed");
      if (failureCode === "tool_budget") throw new Error(failureCode);
      if (required.size || context.materials.some((m) => !evidence.has(JSON.stringify([m.material_id, m.page_index])))) {
        throw new Error(failureCode);
      }
      emit({ type: "collected", evidence_ids: [...evidence.values()] });
    } finally {
      unsubscribe();
      signal.removeEventListener("abort", abort);
    }
  } finally {
    await mcp.close();
  }
}
