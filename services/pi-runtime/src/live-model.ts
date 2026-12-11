import { createModels, createProvider, envApiKeyAuth, type Model } from "@earendil-works/pi-ai";
import { openAICompletionsApi } from "@earendil-works/pi-ai/api/openai-completions.lazy";
import { openaiProvider } from "@earendil-works/pi-ai/providers/openai";

export function liveModel(models: ReturnType<typeof createModels>, env: NodeJS.ProcessEnv) {
  if (!env.PI_MODEL || !env.PI_API_KEY) throw new Error("pi_model_not_configured");
  const api = env.PI_API ?? "openai-responses";
  if (api === "openai-responses") {
    models.setProvider(openaiProvider());
    const model = models.getModel("openai", env.PI_MODEL);
    if (!model) throw new Error("pi_model_not_configured");
    return env.PI_BASE_URL ? { ...model, baseUrl: env.PI_BASE_URL } : model;
  }
  if (api !== "openai-completions" || !env.PI_BASE_URL) throw new Error("pi_model_not_configured");
  const model: Model<"openai-completions"> = {
    id: env.PI_MODEL, name: env.PI_MODEL, provider: "audit-compatible", api, baseUrl: env.PI_BASE_URL,
    reasoning: false, input: ["text"], cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    contextWindow: 8192, maxTokens: 512, samplingParams: { temperature: 0 },
    compat: { supportsStore: false, supportsDeveloperRole: false, supportsUsageInStreaming: false,
      supportsStrictMode: false, maxTokensField: "max_tokens" },
  };
  models.setProvider(createProvider({
    id: model.provider, name: "Audit Chat Completions", baseUrl: model.baseUrl,
    auth: { apiKey: envApiKeyAuth("Pi server key", ["PI_API_KEY"]) },
    models: [model], api: openAICompletionsApi(),
  }));
  return model;
}
