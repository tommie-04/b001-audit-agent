import React, {useEffect, useState} from 'react'
import {Download, ChevronDown} from 'lucide-react'
import {Modal} from './CaseForm'
import {explain, fields, product, issueText} from './display'
import {request} from './client'
import snapshot from './b001-eval.json'
import './evaluation.css'

const labels = {pass:'通过',reject:'驳回',ambiguous:'待复核',applicable:'适用',not_applicable:'不适用',unknown:'适用性待定'}
const tools = {search_rules:'检索条款',list_materials:'列出材料',inspect_material:'逐页取证'}
const profiles = {live:'Qwen3 4B',scripted:'固定策略'}
const state = {known:'已识别', unreadable:'待确认',missing:'确认缺失'}
const verdict = (label,scope) => label ? labels[label]+' · '+labels[scope] : '执行失败'
const ratio = (n,d) => d ? (100*n/d).toFixed(1)+'%  ('+n+'/'+d+')' : '无调用'
const reason = r => r.actual ? explain(r.detail) : issueText(r.reason)

function download(batch, format) {
  const lines = ['# 棱审 · B001 公开集',batch.created,'','两种策略使用相同的 PaddleOCR 快照。']
  for(const [mode,g] of Object.entries(batch.groups)){
    lines.push('', '## '+profiles[mode], '审核正确率 '+ratio(g.correct,g.units),'工具成功率 '+ratio(g.tools_ok,g.tools),'')
    for(const r of g.results) lines.push('- '+r.sample+' · '+r.version+'　预期 '+verdict(r.expected,r.expected_scope)+
      '，实际 '+verdict(r.actual,r.actual_scope)+'。'+reason(r)+' 工具 '+r.tools_ok+'/'+r.tools)
    lines.push('','可读字段文本命中 '+g.matched+'/'+g.readable+'，含定位命中 '+g.localized+'/'+g.readable)
  }
  lines.push('','## RAG')
  for(const r of batch.rag.results) lines.push('- '+(r.ok?'通过':'待检查')+' · '+r.name+' · '+r.question+'　目标 '+r.expected+'，返回 '+r.actual)
  const data = format==='json' ? JSON.stringify(batch,null,2) : lines.join('\n')
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([data],{type:format==='json'?'application/json':'text/markdown;charset=utf-8'}))
  a.download='B001-'+batch.created.replace(/\D/g,'')+'.'+format
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}

function Inspector({r}) {
  return <details className="eval-row">
    <summary><span>{r.sample} · v{r.version}</span>
      <span className={r.correct?'':'eval-miss'}>{r.correct?'一致':r.phase+' · 待排查'}</span><ChevronDown size={16}/></summary>
    <div>
      <p>预期 {verdict(r.expected,r.expected_scope)}　实际 {verdict(r.actual,r.actual_scope)}</p>
      <p>{r.reason==='carrier_not_allowed' && explain(r.reason)+'。'}{reason(r)}</p>
      <p>{r.steps.length?r.steps.map(s=>(tools[s.tool]||'工具')+(s.ok?' ✓':' ×')+(s.elapsed_ms==null?'':' · '+Math.round(s.elapsed_ms)+' ms')).join(' → '):'未调用工具'}</p>
      <p className="caption">隔离评测未关联工作台案件。下方为本次保存的取证记录。</p>
      {r.evidence.map((e,i)=><p key={i}>{fields[e.field]||'证据'} · {state[e.state]}　{explain(e.text)}
        {e.confidence!=null?'　'+(100*e.confidence).toFixed(1)+'%':''}</p>)}
    </div>
  </details>
}

function Retrieval({rag}) {
  return <>
    <p>审核条款混合检索 · Recall@4 {(rag.metrics.hybrid.recall_at_4*100).toFixed(1)}%　MRR@4 {rag.metrics.hybrid.mrr_at_4.toFixed(3)}</p>
    <p className="caption">条款逐题检查全部目标是否进前四，客服检查目标章节是否进前四。离线引用回归不计模型生成质量。</p>
    {[...new Set(rag.results.map(x=>x.name))].map(name=>{
      const rows=rag.results.filter(r=>r.name===name)
      return <details className="eval-row" key={name}><summary><span>{name}</span>
        <span>{rows.filter(r=>r.ok).length} / {rows.length}</span><ChevronDown size={16}/></summary>
        <div>{rows.map((r,i)=><div key={i}><p className={r.ok?'':'eval-miss'}>{r.ok?'✓':'×'} {r.question}</p>
          <p className="caption">目标 {r.expected}　返回 {r.actual}</p></div>)}</div>
      </details>
    })}
  </>
}

export function EvaluationCenter({token,onOpen}) {
  const [data,setData]=useState([snapshot])
  const [index,pick]=useState(0)
  const [tab,setTab]=useState('Agent')
  const [mode,setMode]=useState('live')
  const [filter,select]=useState('all')
  const [online,records]=useState([])
  const [error,setError]=useState('')
  useEffect(()=>{
    if(!token)return
    const c = new AbortController()
    const read = path=>request(path,token,{signal:c.signal}).then(r=>r.json())
    Promise.all([read('/api/evaluations'),read('/api/portal/records?queue=errors')]).then(([batches,runs])=>{
      if(!c.signal.aborted){
        setData(batches.some(b=>b.created===snapshot.created) ? batches : [...batches,snapshot])
        records(runs)
      }
    }).catch(()=>{if(!c.signal.aborted)setError('暂时无法加载本机批次，当前展示内置公开集报告。')})
    return ()=>c.abort()
  },[token])
  const batch=data[index]||snapshot, group=batch.groups[mode]
  const rows=group.results.filter(r=>filter==='all'||r.version===filter||
    (filter==='issues'&&(tab==='OCR'?r.localized<r.readable||r.states.unreadable:!r.correct||r.tools_ok!==r.tools)))
  return <section className="eval-center">
    <div className="eval-actions">
      <label>公开开发集　<select aria-label="评测批次" value={index} onChange={e=>pick(+e.target.value)}>
        {data.map((b,i)=><option key={i} value={i}>{b.created} · {b===snapshot?'内置报告':'本机批次'}</option>)}
      </select></label>
      <div className="actions">{['json','md'].map(f=><button key={f} className="button" onClick={()=>download(batch,f)}>
        <Download size={15}/>{f==='json'?'JSON':'Markdown'}</button>)}</div>
    </div>
    {error&&<p role="alert">{error}</p>}
    <div className="eval-tabs">{['Agent','OCR','RAG'].map(name=><button key={name} aria-pressed={tab===name}
      onClick={()=>{setTab(name);select('all')}}>{name}</button>)}</div>
    {tab==='RAG'?<Retrieval rag={batch.rag}/>:<>
      <div className="eval-cards">
        {Object.entries(profiles).map(([id,name])=>{
          const g=batch.groups[id]
          return <button key={id} aria-pressed={id===mode} onClick={()=>setMode(id)}>
            <strong>{name}</strong>
            {tab==='Agent'?<>
              <span>最终审核正确率 <b>{ratio(g.correct,g.units)}</b></span>
              <span>工具成功率 <b>{ratio(g.tools_ok,g.tools)}</b></span>
            </>:<>
              <span>可读文本命中 <b>{g.matched} / {g.readable}</b></span>
              <span>文本及定位命中 <b>{g.localized} / {g.readable}</b></span>
            </>}
          </button>
        })}
      </div>
      <p className="caption">{tab==='Agent'?'两组复用同一批 PaddleOCR 结果，按首次机器结论与适用性联合计分。执行失败计错，预检跳过不计工具调用。':'仅统计实际取证页中标为可读的字段，定位要求文本匹配且区域重叠度 IoU ≥ 0.5。不能由文字确认的附签连接需人工核对。'}</p>
      <div className="eval-actions"><strong>{profiles[mode]} · 已测 {group.units} / 20</strong>
        <select aria-label="评测筛选" value={filter} onChange={e=>select(e.target.value)}>
          <option value="all">全部案例</option><option value="issues">只看待排查</option>
          <option value="3.0">B001 v3.0</option><option value="3.1">B001 v3.1</option>
        </select>
      </div>
      {rows.map((r,i)=><article key={mode+tab+filter+i}><Inspector r={r}/></article>)}
      {!rows.length&&<p>当前筛选没有记录。</p>}
    </>}
    {token&&<div className="eval-links"><h3>本机异常任务</h3><p className="caption">来自实际申报，独立于公开评测。</p>
      {online.map(r=><button className="text-button" key={r.run_id} onClick={()=>onOpen(r.case_id,r.version,'events',r.run_id)}>
        {r.shop_name} · {product(r)} · {r.version}　查看执行记录 ↗</button>)}
      {!online.length&&!error&&<p>暂无待处理的异常任务。</p>}</div>}
  </section>
}

export function Evaluation({onClose}) {
  return <Modal title="B001 评测快照" onClose={onClose}><EvaluationCenter/></Modal>
}
