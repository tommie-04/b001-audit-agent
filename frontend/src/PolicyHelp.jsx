import { product, caseLabel, runLabel, explain, clause } from './display'
import {api,useList,Transcript} from './Business'
import React, { useEffect, useState, useRef } from 'react'
import { getCase, request } from './client'

import { MessagesSquare, History, Plus, Headphones, Send, BookOpen, ArrowUpRight } from 'lucide-react'
import './policy.css'

const topics = ['电子产品经销商的进货发票要提供哪些信息？','商品标题怎么写？','类目资质申请被拒绝怎么办？']
const rules = ['B001.2 对附签有什么要求？','B001.1 材料编号怎么填？','B001.3 证明需要哪些字段？']
const modes = {clarify:'范围提示',note:'中文要点', generated:'AI 解读', references:'原文检索'}

function Response({ item }) {
  const refs = useRef([])
  function showSource(number) {
    const el = refs.current[number-1]
    if (el) {
      el.open = true
      el.scrollIntoView({ block:'nearest' })
    }
  }
  return <article className="qa-turn">
    <div className="qa-user">{item.question}</div>
    <div className="qa-meta">棱审 · {item.mode !== 'clarify' && (item.version ? 'B001 '+item.version+' · ' : 'TikTok Shop · ')}{modes[item.mode]} {item.retrieval_ms != null && ' · 检索 '+item.retrieval_ms+' ms'}</div>
    {item.facts && <strong>{explain(item.facts)}</strong>}
    <div className="qa-text">{explain(item.answer).split(/(\[\d+\])/).map((part,i) => {
      const n = Number(part.slice(1,-1))
      return i%2 && item.sources[n-1] ? <button className="qa-cite" key={i} onClick={() => showSource(n)}>{part}</button> : part
    })}</div>
    {item.sources.map((s,j) => <details key={j} ref={el => { refs.current[j] = el }} className="qa-source">
      <summary><span>[{j+1}] {s.matched && '命中 · '}{s.title} / {clause(s.section)} {s.page && '第 '+s.page+' 页'}</span></summary>
      <p lang={s.url ? 'en' : 'zh'}>{s.context}</p>
      {s.url && <a href={s.url} target="_blank" rel="noreferrer">查看官方原文 ↗ · 收录于 {s.retrieved.slice(0,10)}</a>}
    </details>)}
  </article>
}

const chatKey = 'lensaudit:policy-chats:v1'

function readChats() {
  try {
    const saved = JSON.parse(localStorage.getItem(chatKey))
    return Array.isArray(saved) ? saved.filter(c => c?.turns?.length) : []
  } catch { return [] }
}

export default function PolicyHelp({ cases=[], token, hosted, submissionIds, tickets, onChange, session, feed, focus }) {
  function title(id,i){
    const item=cases.find(c=>c.case_id===id)
    return item ? caseLabel(item) : '申报记录 '+(i+1)
  }
  const [local, setChats] = useState(session ? [] : readChats)
  const [category,setCategory]=useState('申报与补件')
  const remote=useList(token,session?'threads':null,feed?.stamp)
  const chats=session ? remote.rows.filter(t=>!t.ticket_id).map(t=>({
    ...t, scope:t.scope==='auto'?'':t.scope==='case'?'case:'+t.case_id:t.scope,runId:t.run_id,
    turns:t.messages.filter(m=>m.sender==='assistant').map((m,i)=>({...m.detail,question:t.messages[2*i].body}))
  })) : local
  if(session) tickets=remote.rows.filter(t=>t.ticket_id).map(t=>({...t,id:t.ticket_id,text:t.title,reply:t.status==='answered'}))
  const [showHistory, setShowHistory] = useState(false)
  const [active, setActive] = useState('')
  const [human, setHuman] = useState(hosted)
  const [storageError, setStorageError] = useState(false)
  const threads = [...chats, ...tickets.map(t => ({id:t.id, title:t.text, created:t.created, ticket:t}))]
    .sort((a,b) => b.created.localeCompare(a.created))
  const ticket = tickets.find(t => t.id === active)

  const [scope, setScope] = useState('')
  const [input, setInput] = useState('')
  const log = useRef(null)
  const caseId = scope.startsWith('case:') ? scope.slice(5) : ''
  const version = ['3.0','3.1'].includes(scope) ? scope : ''
  const [runs, setRuns] = useState([])
  const [runId, setRunId] = useState('')
  const [history, setHistory] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!caseId || human) return
    const controller = new AbortController()
    getCase(token, caseId, controller.signal).then(data => {
      if (controller.signal.aborted) return
      const completed = data.runs.filter(r => r.state === 'completed')
      setRuns(completed)
      setRunId(current => completed.some(r => r.run_id === current) ? current : completed[0]?.run_id || '')
      if (!completed.length) setError('该申报暂无已完成的审核。')
    }).catch(e => { if (!controller.signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [caseId, token,human])

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [history,busy,error,ticket,showHistory])

  function openThread(thread) {
    setActive(thread?.id || '')
    setHuman(hosted || !!thread?.ticket)
    setHistory(thread?.turns || [])
    setInput('')
    setError('')
    setShowHistory(false)
    setScope(thread?.scope || '')
    setRunId(thread?.runId || '')
    if (!thread?.scope?.startsWith('case:')) setRuns([])
  }

  const opened=useRef('')
  useEffect(()=>{
    const target=threads.find(t=>t.id===focus)
    if(target && opened.current!==focus){opened.current=focus;openThread(target)}
  },[focus,remote.rows])

  function save(turns) {
    if(session){
      setActive(turns.at(-1).conversation_id)
      setHistory(turns)
      feed.refresh()
      return
    }
    const id = active || crypto.randomUUID()
    const chat = {id, scope, runId, created:new Date().toISOString(), title:turns[0].question, turns}
    const next = [chat, ...chats.filter(c => c.id !== id)].slice(0,30)
    setActive(id)
    setHistory(turns)
    setChats(next)
    try {
      localStorage.setItem(chatKey, JSON.stringify(next))
      setStorageError(false)
    } catch { setStorageError(true) }
  }

  function reset() {
    setActive('')
    setShowHistory(false)
    setHistory([])
    setInput('')
    setError('')
  }

  async function submit(event) {
    event.preventDefault()
    const question = input.trim()
    if (!question || busy || (!human && caseId && !runId)) return
    if (human && session) {
      setBusy(true)
      setError('')
      try {
        const result=active ? await api(token,'tickets/'+active+'/reply',{body:question})
          : await api(token,'tickets',{body:question,category,case_id:caseId||null})
        setActive(active||result.id)
        setInput('')
        feed.refresh()
      } catch(e){setError(e.message)} finally{setBusy(false)}
      return
    }
    if (human) {
      const id = crypto.randomUUID()
      onChange([{id, topic:'人工咨询', caseId, text:question, created:new Date().toISOString()}, ...tickets])
      setActive(id)
      setInput('')
      return
    }
    setBusy(true)
    setError('')
    try {
      const response = await request('/api/support/ask', token, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, conversation_id:session&&active?active:null, auto: !scope, previous_version: history.at(-1)?.version, previous: history.at(-1)?.mode === 'clarify' ? undefined : history.at(-1)?.question, version: version || null, run_id: runId || null }),
      })
      const result = await response.json()
      save([...history, { question, ...result }])
      setInput('')
    } catch (e) {
      setError(e.message)
    } finally { setBusy(false) }
  }

  const prompts = caseId ? ['这次审核的依据是什么？','需要补充哪些材料？'] : version ? rules : scope ? topics : [topics[0], rules[0], topics[2]]
  return <section className="qa-chat" aria-label="规则助手">
    <header>
      <MessagesSquare size={22}/><h2>{human ? '人工客服' : '规则助手'}</h2>
      <button type="button" disabled={busy} onClick={() => openThread()}><Plus size={15}/>新对话</button>
      <button type="button" disabled={busy} aria-expanded={showHistory} onClick={() => setShowHistory(!showHistory)}><History size={15}/>聊天历史</button>
    </header>
    {remote.error && <p role="alert">{remote.error}</p>}
    {showHistory ? <div className="qa-threads">
      {!threads.length && <p>还没有聊天记录</p>}
      {threads.map(t => <button type="button" key={t.id} onClick={() => openThread(t)}>
        <strong>{t.title}</strong><small>{t.ticket ? (t.ticket.status==='closed'?'已解决':t.ticket.reply ? '人工已回复' : '等待人工回复') : t.turns.length+' 轮对话'} · {new Date(t.created).toLocaleString('zh-CN')}</small>
      </button>)}
    </div> : <>
    {hosted ? <a className="qa-local" href="http://127.0.0.1:5173/" target="_blank" rel="noreferrer">打开本地工作台查询规则 ↗</a> :
    <div className="qa-scope">
      {human && session && !active && <>
        <label>问题类型<select value={category} disabled={busy} onChange={e=>setCategory(e.target.value)}>
          {['申报与补件','审核结果','技术问题','规则咨询'].map(c=><option key={c}>{c}</option>)}
        </select></label>
        <label>关联申报<select value={caseId?scope:''} disabled={busy} onChange={e=>setScope(e.target.value)}>
          <option value="">不关联</option>{submissionIds.map((id,i)=><option key={id} value={'case:'+id}>{title(id,i)}</option>)}
        </select></label>
      </>}
      {human && ticket?.messages && <span>{ticket.category} · {ticket.case_id?product(ticket):'未关联申报'} · {ticket.status==='closed'?'已解决':ticket.reply?'已回复':'待回复'}</span>}
      {!human && <>
      <BookOpen size={16}/>
      <label>咨询范围<select disabled={busy} value={scope} onChange={e => {
        setScope(e.target.value); setRunId(''); setRuns([]); reset()
      }}>
        <option value="">自动检索</option>
        <option value="public">TikTok Shop 美国站 · 公开政策</option>
        <option value="3.1">B001 3.1 · 商品申报规则</option>
        <option value="3.0">B001 3.0 · 商品申报规则</option>
        {submissionIds.map((id,i) => <option key={id} value={'case:'+id}>我的申报 · {title(id,i)}</option>)}
      </select></label>
      {runs.length > 0 && <label>审核记录<select disabled={busy} value={runId}
        onChange={e => { setRunId(e.target.value); reset() }}>
        {runs.map(r => <option key={r.run_id} value={r.run_id}>{runLabel(r)}</option>)}
      </select></label>}
      </>}
      <button className="qa-human" type="button" disabled={busy} onClick={() => {
        if (human) openThread()
        else {
          const question = input || history.at(-1)?.question || ''
          reset()
          setHuman(true)
          setInput(question)
        }
      }}><Headphones size={15}/>{human ? '返回规则助手' : '人工客服'}</button>
    </div>}
    <div className="qa-log" ref={log} role="log">
      {human && (ticket?.messages ? <Transcript messages={ticket.messages}/> : ticket ? <article className="qa-turn">
        <div className="qa-user">{ticket.text}</div>
        <div className="qa-meta">人工客服</div>
        <p>{ticket.reply || '已提交，等待人工回复。'}</p>
      </article> : <div className="qa-welcome"><h3>有什么可以帮你？</h3><p>留言后可在聊天历史中查看回复。</p></div>)}
      {!human && !history.length && !busy && <div className="qa-welcome">
        <h3>{caseId ? '一起核对这次审核的依据' : version ? '查询 B001 '+version+' 的申报要求' : '想了解哪项商品政策？'}</h3>
        <p>{caseId ? '根据所选记录的审核结论与命中条款查询。' : version ? '练习市场 Q · 可充电桌面灯。切换版本可核对同一条款的变化。' : '输入问题或选择下方示例。'}</p>
        {prompts.map(q => <button type="button" key={q} onClick={() => setInput(q)}>{q}<ArrowUpRight size={15}/></button>)}
      </div>}
      {history.map((item,i) => <Response key={i} item={item}/>)}
      {busy && <><div className="qa-user">{input}</div><p>正在核对条款…</p></>}
      {error && <p role="alert">{error}</p>}
    </div>
    {storageError && <p role="alert">浏览器存储空间不足，本次对话仅在当前页面保留。</p>}
    {ticket?.status!=='closed' && <form onSubmit={submit}>
      <textarea aria-label={human ? '问题描述' : '你的问题'} rows={2} required maxLength={human ? 1000 : 160} disabled={busy} value={input}
        onChange={e => setInput(e.target.value)} placeholder={human ? '描述你希望人工核对的问题…' : history.length ? '继续追问…' : '输入商品、材料或条款问题…'}
        onKeyDown={e => {
          if (e.key==='Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            e.currentTarget.form.requestSubmit()
          }
        }}/>
      <div>
        <button className="button primary" aria-label={human ? ticket?.messages?'发送追问':'提交工单' : history.length ? '继续追问' : '查询依据'}
          disabled={!input.trim() || busy || !!(!human && caseId && !runId)}><Send size={15}/>{human ? ticket?.messages?'发送追问':'提交工单' : '发送'}</button>
      </div>
    </form>}
    </>}
  </section>
}
