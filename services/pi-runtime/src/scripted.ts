import { fauxAssistantMessage, fauxProvider, fauxToolCall } from "@earendil-works/pi-ai/providers/faux";

import { EvidenceMemory, type Material } from "./memory.ts";

export function scriptedProvider(materials: Material[], version: string, memory?: EvidenceMemory) {
  const provider = fauxProvider();

  provider.setResponses([
    fauxAssistantMessage(fauxToolCall("search_rules", {
      query: `B001 ${version} 第2项：包装最长边、标签载体与附签连接`,
    }, { id: "lookup-carrier" }), { stopReason: "toolUse" }),
    fauxAssistantMessage(fauxToolCall("list_materials", {}, { id: "list-pages" }), { stopReason: "toolUse" }),
    ...materials.map((fallback, i) => () => {
      const material = memory?.next() ?? fallback;
      return fauxAssistantMessage(fauxToolCall("inspect_material", {
      material_id: material.material_id,
      page_index: material.page_index,
      focus: material.role === "certificate_pages" ? "certificate" : "package",
    }, { id: `read-page-${i}` }), { stopReason: "toolUse" });
    }),
    fauxAssistantMessage("已提交本单材料的证据引用。"),
  ]);
  return provider;
}
