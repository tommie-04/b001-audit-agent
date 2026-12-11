import { type Material, pageKey } from "./memory.ts";

/** Short tool arguments for LLMs; the signed material list remains authoritative. */
export class PageHandles {
  private byHandle = new Map<string, Material>();
  private expected: Map<string, Material>;

  constructor(pages: Material[]) {
    this.expected = new Map(pages.map(page => [pageKey(page), page]));
  }

  list(pages: Material[]) {
    const output = pages.map((page, index) => {
      const expected = this.expected.get(pageKey(page));
      if (!expected || expected.role !== page.role) throw new Error("scope_forbidden");
      return { handle: `p${index + 1}`, page };
    });
    if (new Set(output.map(item => pageKey(item.page))).size !== this.expected.size ||
        output.length !== this.expected.size) throw new Error("collection_incomplete");
    this.byHandle = new Map(output.map(item => [item.handle, item.page]));
    return this.remaining(new Set());
  }

  inspect(handle: string) {
    const page = this.byHandle.get(handle);
    if (!page) throw new Error("scope_forbidden");
    return { material_id: page.material_id, page_index: page.page_index,
      focus: page.role === "certificate_pages" ? "certificate" : "package" };
  }

  remaining(observed: ReadonlySet<string>) {
    return [...this.byHandle].filter(([, page]) => !observed.has(pageKey(page)))
      .map(([handle, page]) => ({ page: handle, role: page.role }));
  }
}
