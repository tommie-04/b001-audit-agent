import test from "node:test";
import assert from "node:assert/strict";

import { scriptedProvider } from "../src/scripted.ts";
import { Agent } from "@earendil-works/pi-agent-core";
import { createModels } from "@earendil-works/pi-ai";
import { Type } from "typebox";

test("Pi runs the scripted provider through the registered tool loop", async () => {
  const provider = scriptedProvider([{ material_id: "pack", page_index: 1, role: "package_photos" }], "3.1");
  const models = createModels();
  models.setProvider(provider.provider);
  const agent = new Agent({ initialState: { model: provider.getModel() }, streamFn: models.streamSimple.bind(models) });
  const calls: { name: string; args: object }[] = [];
  agent.state.tools = [
    ["search_rules", Type.Object({ query: Type.String() })],
    ["list_materials", Type.Object({})],
    ["inspect_material", Type.Object({ material_id: Type.String(), page_index: Type.Integer(), focus: Type.String() })],
  ].map(([name, schema]) => ({
    name: name as string, label: name as string, description: name as string, parameters: schema as object,
    execute: async (_id, args) => {
      calls.push({ name: name as string, args });
      return { content: [{ type: "text", text: "{}" }] };
    },
  }));
  await agent.prompt("按任务版本读取包装证据。");
  assert.deepEqual(calls.map(({ name }) => name), ["search_rules", "list_materials", "inspect_material"]);
  assert.match(JSON.stringify(calls[0].args), /80 毫米/);
});
