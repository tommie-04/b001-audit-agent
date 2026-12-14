import test from 'node:test';
import assert from 'node:assert/strict';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { Agent } from '@earendil-works/pi-agent-core';
import { collect, type RunEvent } from '../src/agent.ts';

const ctx = {run_id:'a'.repeat(32), rule_version:'3.1' as const,
  materials:[{material_id:'box',page_index:1,role:'package_photos'}]};

for (const code of ['scope_forbidden','tool_timeout','tool_budget']) {
  test(`trace: paired scripted calls under ${code} (isolated transport)`, async t => {
    const events:RunEvent[]=[];
    process.env.AUDIT_MODEL_MODE='scripted';
    process.env.AUDIT_MCP_URL='http://127.0.0.1:1';
    t.mock.method(Client.prototype,'connect',async()=>{});
    t.mock.method(Client.prototype,'close',async()=>{});
    t.mock.method(Client.prototype,'callTool',async()=>{
      if (code==='tool_timeout') throw new Error('Request timed out: private payload');
      return {isError:true, content:[{type:'text',text:'scope_forbidden: private payload'}]};
    });
    if (code==='tool_budget') {
      // Exercise the real host budget hook without asking a provider to loop.
      t.mock.method(Agent.prototype,'prompt',async function(this:Agent){
        const tool=this.state.tools.find(t=>t.name==='list_materials')!;
        for(let i=0;i<8;i++) await tool.execute(`call-${i}`,{}).catch(()=>{});
        const action=await this.beforeToolCall!({toolCall:{id:'over'}} as never);
        assert.equal(action?.block,true);
      });
    }
    await assert.rejects(collect(ctx,'local-test',e=>events.push(e),new AbortController().signal),new RegExp(code));
    assert.equal(events.filter(e=>e.type==='model_started').length,0);
    assert.equal(events.at(-1)?.error_code,code);
    assert.doesNotMatch(JSON.stringify(events), /private payload|local-test/);
    if(code==='tool_budget') {
      assert.equal(events.find(e=>e.type==='budget_exhausted')?.calls,8);
    } else {
      const starts=events.filter(e=>e.type==='tool_started');
      assert.ok(starts.length>0);
      for(const e of starts) {
        const end=events.find(f=>f.type==='tool_finished'&&f.tool_index===e.tool_index);
        assert.equal(end?.error_code,code);
        assert.equal(end?.call_id,e.call_id);
      }
    }
  });
}
