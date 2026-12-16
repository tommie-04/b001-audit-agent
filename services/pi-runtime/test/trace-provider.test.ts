import test, { type TestContext } from "node:test";
import assert from "node:assert/strict";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { collect, type RunEvent } from "../src/agent.ts";

function fixture(t: TestContext, actions: string[], retries = 0) {
  Object.assign(process.env, { AUDIT_MODEL_MODE:"live", PI_MAX_RETRIES:String(retries),
    PI_BASE_URL:"http://127.0.0.1:11434", AUDIT_MCP_URL:"http://127.0.0.1:1" });
  const materials = [{material_id:"private-page", page_index:1, role:"package_pages"}];
  const events: RunEvent[] = [];
  const states: any[] = [];
  t.mock.method(Client.prototype,"connect",async()=>{});
  t.mock.method(Client.prototype,"close",async()=>{});
  t.mock.method(Client.prototype,"callTool",async({name}:{name:string})=>({
    structuredContent: name==="list_materials" ? {materials} : name==="search_rules"
      ? {clauses:[{rule_version:"3.0",clause_id:"B001.2",text:"private-rule"}]}
      : {evidence_id:"observed",fields:[]}
  }));
  t.mock.method(globalThis,"fetch",async(url:string, init:RequestInit)=>{
    assert.equal(url,"http://127.0.0.1:11434/api/chat");
    const request = JSON.parse(String(init.body));
    assert.equal(request.think,false);
    assert.doesNotMatch(String(init.body), /private-page|private-rule|private-token/);
    states.push(JSON.parse(request.messages[1].content));
    const action = actions.shift() ?? "finish";
    if (action==="offline") return new Response(null,{status:503});
    const content=JSON.stringify({action,query:action==="search_rules"?"包装附签":"",
      page:action==="inspect_material"?"p1":""});
    return Response.json({done:true,model:"qwen3:4b",message:{role:"assistant",content},
      prompt_eval_count:10,eval_count:5});
  });
  return {events,states,run:()=>collect({run_id:"b".repeat(32),rule_version:"3.0",materials},
    "private-token",e=>events.push(e),AbortSignal.timeout(5000))};
}

test("the scheduler sees only pending tools and scoped page handles, with measured usage",async t=>{
  const {events,states,run}=fixture(t,["offline","list_materials","search_rules","inspect_material"],1);
  await run();
  assert.equal(states.length,4);
  assert.deepEqual(states[2].pending,["search_rules"]);
  assert.equal(states[3].pages[0].page,"p1");
  assert.equal(states[3].remaining,6);
  const responses=events.filter(e=>e.type==="model_finished");
  assert.equal(responses[0].error_code,"provider_unavailable");
  assert.equal(responses[1].retry_count,1);
  assert.ok(responses.slice(1).every(e=>e.total_tokens===15));
  assert.deepEqual(events.find(e=>e.type==="collected")?.evidence_ids,["observed"]);
  assert.doesNotMatch(JSON.stringify(events), /private-rule|private-token/);
});
test("early finish prompts twice then fails without a fabricated observation",async t=>{
  const {events,states,run}=fixture(t,[]);
  await assert.rejects(run(),/collection_incomplete/);
  assert.equal(events.filter(e=>e.type==="host_reminder").length,2);
  assert.equal(states.length,3);
});
for(const [action,reason] of [["offline","provider_unavailable"],["inspect_material","invalid_tool_arguments"]]){
  test("no fallback after "+reason,async t=>{
    const {events,run}=fixture(t,[action]);
    await assert.rejects(run(),new RegExp(reason));
    assert.ok(!events.some(e=>e.type==="collected"||e.type==="tool_started"));
  });
}
