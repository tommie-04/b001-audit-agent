import type { Model } from "@earendil-works/pi-ai";

export function liveSettings(env: NodeJS.ProcessEnv) {
  const baseUrl = env.PI_BASE_URL || "http://127.0.0.1:11434";
  const timeout_ms = Number(env.PI_TIMEOUT_MS ?? 45000);
  const max_retries = Number(env.PI_MAX_RETRIES ?? 0);
  if (!/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(baseUrl) || !URL.canParse(baseUrl) ||
      !Number.isInteger(timeout_ms) || timeout_ms < 1 || timeout_ms > 110000 ||
      !Number.isInteger(max_retries) || max_retries < 0 || max_retries > 2)
    throw new Error("pi_model_not_configured");
  return {baseUrl, params: {provider:"ollama", model:"qwen3:4b", timeout_ms, max_retries,
    temperature:0, max_tokens:128, thinking:false}};
}

// Pi runs the tools. The custom stream function adapts Ollama's JSON output to Pi events.
export function liveModel(env: NodeJS.ProcessEnv): Model<"ollama-chat"> {
  const {baseUrl,params} = liveSettings(env);
  return {id:params.model, name:params.model, provider:params.provider, api:"ollama-chat", baseUrl,
    reasoning:false, input:["text"], cost:{input:0,output:0,cacheRead:0,cacheWrite:0},
    contextWindow:8192, maxTokens:params.max_tokens};
}
