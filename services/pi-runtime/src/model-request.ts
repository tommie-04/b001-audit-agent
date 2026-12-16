import { createHash, randomUUID } from "node:crypto";
import { createAssistantMessageEventStream, type AssistantMessage } from "@earendil-works/pi-ai";
import type { RunEvent } from "./agent.ts";
import type { liveSettings } from "./live-model.ts";

export const providerErrors = ["provider_timeout", "provider_unavailable", "provider_rejected"];
type State = {
  pending: string[];
  pages: {page:string; role:string}[];
  remaining: number;
  instruction: string;
  lastError?: string;
};

export function modelRequest(settings: ReturnType<typeof liveSettings>, round:number,
  prompt_sha256:string, emit:(e: RunEvent)=>void, signal:AbortSignal, state:State) {
  const {params,baseUrl} = settings;
  const actions = [...state.pending];
  if (state.pages.length) actions.push("inspect_material");
  const format = {type:"object",additionalProperties:false,properties:{
    action:{type:"string",enum:[...actions, "finish"]},
    query:{type:"string"}, page:{type:"string",enum:["", ...state.pages.map(p=>p.page)]},
  },required:["action","query","page"]};
  const system = "每轮只选一个未完成工具。search_rules 的 query 写具体检索词。list_materials 无参数。inspect_material 的 page 填未读页代号。无关参数填空字符串。待办和未读页都为空才能 finish。";
  const messages = [{role:"system",content:system},{role:"user",content:JSON.stringify(state)}];
  const base = {...params,round,prompt_sha256,model_mode:"live",
    config_sha256:createHash("sha256").update(JSON.stringify([params,system])).digest("hex")};
  const stream = createAssistantMessageEventStream();
  let error:string|undefined;
  const message: AssistantMessage = {
    role:"assistant",api:"ollama-chat",provider:params.provider,model:params.model,content:[],
    stopReason:"stop",timestamp:Date.now(),usage:{input:0,output:0,cacheRead:0,cacheWrite:0,totalTokens:0,
      cost:{input:0,output:0,cacheRead:0,cacheWrite:0,total:0}}
  };
  async function run() {
    for (let retry=0;retry<=params.max_retries;retry++) {
      const started = performance.now();
      const timer = AbortSignal.timeout(params.timeout_ms);
      const meta = {...base,retry_count:retry};
      emit({type:"model_started",...meta});
      let status:number|undefined, usage = {}, choices:object[]=[];
      error = undefined;
      try {
        const res = await fetch(baseUrl+"/api/chat",{method:"POST",redirect:"error",
          signal:AbortSignal.any([timer,signal]), headers:{"Content-Type":"application/json"},
          body:JSON.stringify({model:params.model,stream:false,think:false,format,messages,
            options:{temperature:params.temperature,num_predict:params.max_tokens}})});
        status=res.status;
        if(!res.ok) throw new Error();
        const body=await res.json();
        if(body.model!==params.model || !body.done || body.message?.role!=="assistant") throw new Error();
        if(Number.isSafeInteger(body.prompt_eval_count) && Number.isSafeInteger(body.eval_count)) {
          const input=body.prompt_eval_count, output=body.eval_count;
          usage={input_tokens:input,output_tokens:output,total_tokens:input+output};
          Object.assign(message.usage,{input,output,totalTokens:input+output});
        }
        if(body.done_reason==="length") {error="model_truncated";throw new Error();}
        const obj=JSON.parse(body.message.content);
        if(!obj || Object.keys(obj).sort().join()!=="action,page,query" ||
           typeof obj.query!=="string" || typeof obj.page!=="string") throw new Error();
        const {action,query,page}=obj;
        if(action==="finish") {
          message.content=[{type:"text",text:"结束取证请求"}];
        } else {
          if(!actions.includes(action) || (action==="inspect_material" && !state.pages.some(p=>p.page===page)) ||
             (action==="search_rules" && (!query.trim() || query.length>500))) throw new Error();
          const args=action==="search_rules"?{query}:action==="inspect_material"?{page}:{};
          const id=randomUUID();
          choices=[{tool:action,call_id:id}];
          message.content=[{type:"toolCall",id,name:action,arguments:args}];
          message.stopReason="toolUse";
        }
      } catch {
        error ??= signal.aborted?"model_aborted":timer.aborted?"provider_timeout":
          !status || status>=500?"provider_unavailable":status===200?"invalid_tool_arguments":"provider_rejected";
      }
      emit({type:"model_finished", ...meta,...usage,choices,elapsed_ms:Math.round(performance.now()-started),
        http_status:status,error_code:error,stop_reason:error?"error":message.stopReason});
      if (!error || !["provider_timeout","provider_unavailable"].includes(error)) break;
    }
    if (error) {
      message.errorMessage=error;
      message.stopReason="error";
      stream.push({type:"error", reason:"error", error:message});
    } else {
      stream.push({type:"done",reason:message.stopReason as "stop"|"toolUse",message});
    }
    stream.end(message);
  }
  void run();
  return {stream,finish:()=>error};
}
