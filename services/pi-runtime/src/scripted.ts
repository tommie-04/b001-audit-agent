import { fauxAssistantMessage, fauxProvider, fauxToolCall } from "@earendil-works/pi-ai/providers/faux";

type Material = { material_id: string; page_index: number; role: string };

export function scriptedProvider(materials: Material[], version: string) {
  const provider = fauxProvider();
  const threshold = version === "3.0" ? 100 : 80;
  provider.setResponses([
    fauxAssistantMessage(fauxToolCall("search_rules", {
      query: `包装最长边 ${threshold} 毫米 固定在包装上 附签`,
    }, { id: "lookup-carrier" }), { stopReason: "toolUse" }),
    fauxAssistantMessage(fauxToolCall("list_materials", {}, { id: "list-pages" }), { stopReason: "toolUse" }),
    ...materials.map((material, i) => fauxAssistantMessage(fauxToolCall("inspect_material", {
      material_id: material.material_id,
      page_index: material.page_index,
      focus: material.role === "certificate_pages" ? "certificate" : "package",
    }, { id: `read-page-${i}` }), { stopReason: "toolUse" })),
    fauxAssistantMessage("已提交本单材料的证据引用。"),
  ]);
  return provider;
}
