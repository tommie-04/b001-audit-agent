import { createHash } from "node:crypto";
import type { AssistantMessage } from "@earendil-works/pi-ai";
import type { RunEvent } from "./agent.ts";
import type { liveSettings } from "./live-model.ts";

export const providerErrors = [
  "provider_quota_exhausted",
  "provider_auth_failed",
  "provider_rate_limited",
  "provider_timeout",
  "provider_unavailable",
  "provider_rejected",
];

function classify(status: number, raw: string) {
  if (/throttl|rate.?limit/i.test(raw)) return "provider_rate_limited";
  if (status === 402 || /quota|balance|arrear|allocation|insufficient|overdue|free.?tier|prepaid/i.test(raw))
    return "provider_quota_exhausted";
  if (status === 401 || /unauthorized|invalid.?api.?key|authentication/i.test(raw)) return "provider_auth_failed";
  if (status === 429) return "provider_rate_limited";
  if ([408, 504].includes(status)) return "provider_timeout";
  return status >= 500 ? "provider_unavailable" : "provider_rejected";
}

const tokens = (n: unknown) => (typeof n === "number" && Number.isSafeInteger(n) && n >= 0 ? n : null);
function measured(u?: Record<string, any>) {
  return {
    input_tokens: tokens(u?.prompt_tokens ?? u?.input_tokens),
    output_tokens: tokens(u?.completion_tokens ?? u?.output_tokens),
    total_tokens: tokens(u?.total_tokens),
    cache_read_tokens: tokens((u?.prompt_tokens_details ?? u?.input_tokens_details)?.cached_tokens),
    reasoning_tokens: tokens((u?.completion_tokens_details ?? u?.output_tokens_details)?.reasoning_tokens),
  };
}

// The OpenAI SDK throws before Pi's onProviderStreamEvent for SSE error frames.
// Observe only error envelopes; forward the original bytes for SDK stream parsing.
function observeErrors(res: Response, reject: (code: unknown) => void) {
  if (!res.body) return res;
  const decoder = new TextDecoder();
  let pending = "";
  function check(line: string) {
    if (!line.includes('"error"') && !line.includes('"code"')) return;
    let obj;
    try {
      obj = JSON.parse(line.replace(/^data:\s*/, ""));
    } catch {
      return;
    }
    if (obj?.error || (obj?.code && !obj.choices && !obj.type))
      reject(obj.error?.code ?? obj.code ?? obj.error?.type);
  }
  const body = res.body.pipeThrough(
    new TransformStream({
      transform(bytes, controller) {
        pending += decoder.decode(bytes, { stream: true });
        const lines = pending.split("\n");
        pending = lines.pop()!;
        if (pending.length > 1048576) throw new Error("pi_model_failed");
        for (const line of lines) check(line);
        controller.enqueue(bytes);
      },
      flush() {
        check(pending + decoder.decode());
      },
    }),
  );
  return new Response(body, { status: res.status, headers: res.headers });
}

// One instance per Pi turn. Pi's provider still parses the actual stream and builds tool results.
export function modelRequest(
  settings: ReturnType<typeof liveSettings>,
  round: number,
  prompt_sha256: string,
  emit: (e: RunEvent) => void,
  signal: AbortSignal,
) {
  const { params, api } = settings;
  const base = {
    ...params,
    round,
    prompt_sha256,
    model_mode: "live",
    config_sha256: createHash("sha256")
      .update(JSON.stringify([settings.baseUrl, api, params]))
      .digest("hex"),
  };
  const fragments = new Map<number, string>();
  let status: number | undefined, providerCode: string | undefined, responseModel: string | undefined;
  let failure: string | undefined,
    started: number | undefined,
    retry = 0;
  let timer: AbortSignal | undefined;
  let usage = measured();
  function reject(code: unknown) {
    const raw = String(code ?? "");
    providerCode = /^[\w.-]{1,64}$/.test(raw) && !/sk-|bearer|token|secret/i.test(raw) ? raw : undefined;
    failure = classify(status ?? 0, raw);
  }
  function finish(message?: AssistantMessage, error?: string) {
    const choices =
      message?.content.filter((c) => c.type === "toolCall").map((c) => ({ tool: c.name, call_id: c.id })) ?? [];
    const stop = message?.stopReason;
    if (!failure && timer?.aborted && (!message || stop === "error" || stop === "aborted"))
      failure = "provider_timeout";
    if (!failure && (stop === "error" || stop === "aborted"))
      failure = stop === "error" ? "pi_model_failed" : "model_aborted";
    if (!failure && stop === "length") failure = "model_truncated";
    if (!failure && message && !choices.length && !message.content.some((c) => c.type === "text" && c.text.trim()))
      failure = "model_empty_response";
    // A partial JSON object repaired by a streaming parser is not a valid tool request.
    if (!failure && choices.length && api === "openai-completions") {
      try {
        if (fragments.size !== choices.length) throw new Error();
        for (const raw of fragments.values()) {
          const value = JSON.parse(raw);
          if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error();
        }
      } catch {
        failure = "invalid_tool_arguments";
      }
    }
    failure ??= error;
    if (started !== undefined) {
      emit({
        type: "model_finished",
        ...base,
        ...usage,
        choices,
        retry_count: retry,
        elapsed_ms: Math.round(performance.now() - started),
        http_status: status,
        provider_code: providerCode,
        response_model: responseModel,
        error_code: failure,
        stop_reason: failure && !stop ? "error" : stop,
      });
      started = undefined;
    }
    return failure;
  }
  const request: typeof fetch = async (input, init) => {
    for (retry = 0; ; retry++) {
      if (signal.aborted || init?.signal?.aborted) throw new Error("model_aborted");
      status = providerCode = failure = undefined;
      timer = AbortSignal.timeout(params.timeout_ms);
      started = performance.now();
      emit({ type: "model_started", ...base, retry_count: retry });
      const combined = AbortSignal.any([timer, signal, ...(init?.signal ? [init.signal] : [])]);
      try {
        const res = await fetch(input, { ...init, redirect: "error", signal: combined });
        status = res.status;
        if (res.ok) return api === "openai-completions" && status === 200 ? observeErrors(res, reject) : res;
        const body = await res.json().catch(() => null);
        reject(body?.error?.code ?? body?.code ?? body?.error?.type);
      } catch {
        failure = timer.aborted ? "provider_timeout" : signal.aborted ? "model_aborted" : "provider_unavailable";
      }
      // Never retry a partial stream, authentication, quota, throttling or refusal.
      if (retry >= params.max_retries || !["provider_unavailable", "provider_timeout"].includes(failure!))
        throw new Error(failure);
      finish();
    }
  };
  return {
    finish,
    options: {
      fetch: request,
      maxRetries: 0,
      timeoutMs: params.timeout_ms * (params.max_retries + 1) + 1000,
      ...(api === "openai-completions" ? { temperature: params.temperature, maxTokens: params.max_tokens } : {}),
      onPayload(payload: unknown) {
        if (params.provider === "bailian")
          return { ...(payload as object), enable_thinking: params.thinking, tool_choice: "auto" };
      },
      onProviderStreamEvent(data: unknown) {
        const chunk = data as Record<string, any>;
        const choice = chunk?.choices?.[0];
        const model = chunk?.model ?? chunk?.response?.model;
        if (typeof model === "string") responseModel = model;
        const raw = chunk?.usage ?? choice?.usage ?? chunk?.response?.usage;
        if (raw) usage = measured(raw);
        if (
          chunk?.error ||
          chunk?.response?.error ||
          choice?.finish_reason === "content_filter" ||
          choice?.delta?.refusal
        ) {
          reject(chunk?.error?.code ?? chunk?.response?.error?.code);
          throw new Error(failure);
        }
        for (const call of choice?.delta?.tool_calls ?? []) {
          const i = call.index ?? 0;
          fragments.set(i, (fragments.get(i) ?? "") + (call.function?.arguments ?? ""));
        }
      },
    },
  };
}
