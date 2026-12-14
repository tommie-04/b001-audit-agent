// Local protocol fixture only: no model or external endpoint is contacted.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { collect, type RunEvent } from '../src/agent.ts';

test('provider stream fixture: real loop emits tool choice and reminders, not content or synthetic usage', async t => {
  let requests=0;
  const server=createServer((req,res)=>{
    req.resume();
    const first=++requests===1;
    const delta=first?{role:'assistant',tool_calls:[{index:0,id:'list-pages',type:'function',function:{name:'list_materials',arguments:'{}'}}]}:{role:'assistant',content:'private answer'};
    const packet={id:'local',object:'chat.completion.chunk',created:1,model:'unit',choices:[{index:0,delta,finish_reason:first?'tool_calls':'stop'}]};
    res.writeHead(200,{'content-type':'text/event-stream'});
    res.end('data: '+JSON.stringify(packet)+'\n\ndata: [DONE]\n\n');
  });
  await new Promise<void>(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(()=>{server.closeAllConnections();server.close()});
  const address=server.address();
  assert.ok(address && typeof address==='object');
  Object.assign(process.env,{AUDIT_MODEL_MODE:'live', PI_API:'openai-completions', PI_MODEL:'unit', PI_API_KEY:'unit-only',
    PI_BASE_URL:`http://127.0.0.1:${address.port}/v1`, AUDIT_MCP_URL:'http://127.0.0.1:1'});
  t.mock.method(Client.prototype,'connect',async()=>{});
  t.mock.method(Client.prototype,'close',async()=>{});
  t.mock.method(Client.prototype,'callTool',async()=>({structuredContent:{materials:[]}}));
  const events: RunEvent[]=[];
  await assert.rejects(collect({run_id:'b'.repeat(32),rule_version:'3.0',materials:[]},'unit-only',
    e=>events.push(e),AbortSignal.timeout(5000)),/collection_incomplete/);
  assert.equal(events.filter(e=>e.type==='host_reminder').length,2);
  const responses=events.filter(e=>e.type==='model_finished');
  assert.equal(responses.length,requests);
  assert.equal(events.filter(e=>e.type==='model_started').length,requests);
  assert.deepEqual(responses[0].choices,[{tool:'list_materials',call_id:'list-pages'}]);
  assert.ok(responses.every(e=>e.total_tokens==null));
  assert.doesNotMatch(JSON.stringify(events),/private answer|unit-only/);
});
