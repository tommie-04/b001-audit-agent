import { strict as assert } from "node:assert";
import test from "node:test";
import { createModels } from "@earendil-works/pi-ai";
import { liveModel } from "../src/live-model.ts";

test("an explicit Chat Completions endpoint registers its local model with Pi", () => {
  const models = createModels();
  const env = { PI_API: "openai-completions", PI_BASE_URL: "http://127.0.0.1:8189/v1",
    PI_MODEL: "default_model", PI_API_KEY: "local" };
  const model = liveModel(models, env);
  assert.equal(models.getModel(model.provider, model.id)?.api, "openai-completions");
  assert.equal(model.baseUrl, env.PI_BASE_URL);
  assert.throws(() => liveModel(models, { ...env, PI_BASE_URL: "" }), /pi_model_not_configured/);
});
