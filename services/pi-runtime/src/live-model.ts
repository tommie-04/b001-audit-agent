import { createModels, createProvider, envApiKeyAuth, type Model } from "@earendil-works/pi-ai";
import { openAICompletionsApi } from "@earendil-works/pi-ai/api/openai-completions.lazy";
import { openaiProvider } from "@earendil-works/pi-ai/providers/openai";

const BEIJING = "https://dashscope.aliyuncs.com/compatible-mode/v1";

export function liveSettings(env: NodeJS.ProcessEnv) {
  const bailian = env.PI_PROVIDER === "bailian";
  const api = env.PI_API || (bailian ? "openai-completions" : "openai-responses");
  const provider = env.PI_PROVIDER || (api === "openai-responses" ? "openai" : "openai-compatible");
  const key = env.PI_API_KEY || (bailian ? env.DASHSCOPE_API_KEY : undefined);
  const model = env.PI_MODEL || (bailian ? "qwen4-35b-a3b" : "");
  const baseUrl = (env.PI_BASE_URL || (bailian ? BEIJING : "")).replace(/\/+$/, "");
  const timeout_ms = Number(env.PI_TIMEOUT_MS ?? 20000);
  const max_retries = Number(env.PI_MAX_RETRIES ?? 0);
  const temperature = Number(env.PI_TEMPERATURE ?? 0);
  const max_tokens = Number(env.PI_MAX_TOKENS ?? (bailian ? 1024 : 512));
  const thinking = env.PI_ENABLE_THINKING === "1";
  const invalid = new Error("pi_model_not_configured");
  if (
    !key?.trim() ||
    !model ||
    !["openai", "openai-compatible", "bailian"].includes(provider) ||
    !["openai-responses", "openai-completions"].includes(api) ||
    (bailian && api !== "openai-completions") ||
    (api === "openai-completions" && !baseUrl) ||
    !Number.isInteger(timeout_ms) ||
    timeout_ms < 1 ||
    timeout_ms > 110000 ||
    !Number.isInteger(max_retries) ||
    max_retries < 0 ||
    max_retries > 2 ||
    !Number.isInteger(max_tokens) ||
    max_tokens < 1 ||
    max_tokens > 32768 ||
    !(temperature >= 0 && temperature <= 2) ||
    !["0", "1"].includes(env.PI_ENABLE_THINKING ?? "0")
  )
    throw invalid;
  if (baseUrl) {
    if (!URL.canParse(baseUrl)) throw invalid;
    const url = new URL(baseUrl);
    const local = ["127.0.0.1", "localhost", "[::1]"].includes(url.hostname) && url.protocol === "http:";
    if (
      url.username ||
      url.password ||
      url.search ||
      url.hash ||
      (!local && url.protocol !== "https:") ||
      (bailian && !local && baseUrl !== BEIJING)
    )
      throw invalid;
  }
  return {
    key,
    baseUrl,
    api,
    params: { provider, model, timeout_ms, max_retries, temperature, max_tokens, thinking },
  };
}

export function liveModel(models: ReturnType<typeof createModels>, env: NodeJS.ProcessEnv) {
  const { api, baseUrl, params } = liveSettings(env);
  if (api === "openai-responses") {
    models.setProvider(openaiProvider());
    const model = models.getModel("openai", params.model);
    if (!model) throw new Error("pi_model_not_configured");
    return baseUrl ? { ...model, baseUrl } : model;
  }
  if (api !== "openai-completions") throw new Error("pi_model_not_configured");
  const model: Model<"openai-completions"> = {
    id: params.model,
    name: params.model,
    provider: "audit-compatible",
    api,
    baseUrl,
    reasoning: false,
    input: ["text"],
    cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    contextWindow: 32768,
    maxTokens: params.max_tokens,
    samplingParams: { temperature: params.temperature },
    compat: {
      supportsStore: false,
      supportsDeveloperRole: false,
      supportsUsageInStreaming: params.provider === "bailian",
      supportsStrictMode: false,
      maxTokensField: "max_tokens",
    },
  };
  models.setProvider(
    createProvider({
      id: model.provider,
      name: "Audit Chat Completions",
      baseUrl: model.baseUrl,
      auth: { apiKey: envApiKeyAuth("Pi server key", ["PI_API_KEY"]) },
      models: [model],
      api: openAICompletionsApi(),
    }),
  );
  return model;
}
