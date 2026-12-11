export type Material = { material_id: string; page_index: number; role: string };
type Observation = { evidence_id: string; fields: {kind: string; state: string}[] };

export const pageKey = (page: Pick<Material, "material_id" | "page_index">) =>
  JSON.stringify([page.material_id, page.page_index]);

/** Facts stay attached to their source. A readable second page may guide the
 * next call; only the Python policy may establish same-subject identity. */
export class EvidenceMemory {
  readonly pages: Material[];
  readonly observed = new Map<string, Observation>();
  constructor(pages: Material[]) { this.pages = pages; }

  observe(page: Pick<Material, "material_id" | "page_index">, observation: Observation) {
    this.observed.set(pageKey(page), observation);
  }

  next() {
    const remaining = this.pages.filter(page => !this.observed.has(pageKey(page)));
    if (this.snapshot().unresolved.some(field => ["carrier","tag_connected","label_model","label_number"].includes(field))) {
      return remaining.find(page => page.role === "tag_photos") ?? remaining[0];
    }
    return remaining[0];
  }

  snapshot() {
    const observations = [...this.observed.values()];
    return {
      evidence_ids: observations.map(item => item.evidence_id),
      unresolved: [...new Set(observations.flatMap(item => item.fields.filter(field => field.state !== "known").map(field => field.kind)))],
      remaining_pages: this.pages.length - this.observed.size,
    };
  }
}
