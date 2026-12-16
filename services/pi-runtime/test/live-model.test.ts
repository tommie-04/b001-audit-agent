import assert from "node:assert/strict";
import test from "node:test";
import { liveModel, liveSettings } from "../src/live-model.ts";

test("Pi uses the local Qwen model and a bounded request policy", () => {
  const model = liveModel({});
  assert.equal(model.provider, "ollama");
  assert.equal(model.id, "qwen3:4b");
  assert.equal(model.baseUrl, "http://127.0.0.1:11434");
  assert.equal(liveSettings({PI_MAX_RETRIES:"1"}).params.max_retries, 1);
  for (const env of [{PI_BASE_URL:"https://example.org"}, {PI_BASE_URL:"http://127.0.0.1:80@host"},
    {PI_BASE_URL:"http://127.0.0.1:99999"}, {PI_TIMEOUT_MS:"0"}, {PI_MAX_RETRIES:"3"}])
    assert.throws(() => liveSettings(env), /pi_model_not_configured/);
});
