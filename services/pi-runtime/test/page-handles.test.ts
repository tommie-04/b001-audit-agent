import test from "node:test";
import assert from "node:assert/strict";
import { PageHandles } from "../src/page-handles.ts";
import { pageKey } from "../src/memory.ts";

test("live page handles resolve only pages listed for this run", () => {
  const pages = [{ material_id: "opaque", page_index: 2, role: "certificate_pages" }];
  const handles = new PageHandles(pages);
  assert.throws(() => handles.inspect("p1"), /scope_forbidden/);
  assert.throws(() => handles.list([{ ...pages[0], material_id: "foreign" }]), /scope_forbidden/);
  assert.deepEqual(handles.list(pages), [{ page: "p1", role: "certificate_pages" }]);
  assert.deepEqual(handles.inspect("p1"), { material_id: "opaque", page_index: 2, focus: "certificate" });
  assert.deepEqual(handles.remaining(new Set([pageKey(pages[0])])), []);
});
