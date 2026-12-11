import test from "node:test";
import assert from "node:assert/strict";
import { EvidenceMemory } from "../src/memory.ts";

const pages = ["package_photos", "certificate_pages", "tag_photos"].map((role, i) =>
  ({ material_id: String(i), page_index: 1, role }));
test("an unreadable label prioritises the authorized tag page before the certificate", () => {
  const state = new EvidenceMemory(pages);
  state.observe(pages[0], { evidence_id: "ev1", fields: [{kind:"label_model",state:"unreadable"}] });
  assert.equal(state.next()?.material_id, "2");
  assert.deepEqual(state.snapshot().unresolved, ["label_model"]);
  state.observe(pages[2], { evidence_id: "ev2", fields: [{kind:"label_model",state:"known"}] });
  assert.equal(state.next()?.material_id, "1");
  assert.deepEqual(state.snapshot().unresolved, ["label_model"]);
});
test("complete pages use the input order and produce one reference per page", () => {
  const state = new EvidenceMemory(pages.slice(0,2));
  for (const page of pages.slice(0,2)) {
    assert.equal(state.next()?.material_id, page.material_id);
    state.observe(page, { evidence_id: page.material_id, fields: [] });
  }
  assert.equal(state.next(), undefined);
  assert.deepEqual(state.snapshot().evidence_ids, ["0","1"]);
});
