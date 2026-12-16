import React, { useEffect, useState, useRef } from 'react'
import { getCase, request } from './client'

import { MessagesSquare, RotateCcw, Send, BookOpen, ArrowUpRight } from 'lucide-react'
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
    <div className="qa-meta">棱审 · {modes[item.mode]} {item.retrieval_ms != null && ' · 检索 '+item.retrieval_ms+' ms'}</div>
    {item.facts && <strong>{item.facts}</strong>}
    <div className="qa-text">{item.answer.split(/(\[\d+\])/).map((part,i) => {
      const n = Number(part.slice(1,-1))
      return i%2 && item.sources[n-1] ? <button className="qa-cite" key={i} onClick={() => showSource(n)}>{part}</button> : part
    })}</div>
    {item.sources.map((s,j) => <details key={j} ref={el => { refs.current[j] = el }} className="qa-source">
      <summary><span>[{j+1}] {s.matched && '命中 · '}{s.title} / {s.section} {s.page && '第 '+s.page+' 页'}</span></summary>
      <p lang={s.url ? 'en' : 'zh'}>{s.context}</p>
      {s.url && <a href={s.url} target="_blank" rel="noreferrer">查看官方原文 ↗ · 收录于 {s.retrieved.slice(0,10)}</a>}
    </details>)}
  </article>
}

export default function PolicyHelp({ token, hosted, submissionIds }) {
  const [scope, setScope] = useState('')
  const [input, setInput] = useState('')
  const log = useRef(null)
  const caseId = scope.startsWith('case:') ? scope.slice(5) : ''
  const version = caseId ? '' : scope
  const [runs, setRuns] = useState([])
  const [runId, setRunId] = useState('')
  const [history, setHistory] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!caseId) return
    const controller = new AbortController()
    getCase(token, caseId, controller.signal).then(data => {
      if (controller.signal.aborted) return
      const completed = data.runs.filter(r => r.state === 'completed')
      setRuns(completed)
      setRunId(completed[0]?.run_id || '')
      if (!completed.length) setError('该申报暂无已完成的审核。')
    }).catch(e => { if (!controller.signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [caseId, token])

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [history,busy,error])

  function reset() {
    setHistory([])
    setInput('')
    setError('')
  }

  async function submit(event) {
    event.preventDefault()
    const question = input.trim()
    if (!question || busy || (caseId && !runId)) return
    setBusy(true)
    setError('')
    try {
      const response = await request('/api/support/ask', token, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, previous: history.at(-1)?.mode === 'clarify' ? undefined : history.at(-1)?.question, version: version || null, run_id: runId || null }),
      })
      const result = await response.json()
      setHistory([...history, { question, ...result }])
      setInput('')
    } catch (e) {
      setError(e.message.includes('support_index_unavailable') ? '知识库暂不可用，请检查本地索引或提交工单。' : e.message)
    } finally { setBusy(false) }
  }

  if (hosted) return <section className="portal-panel qa-public">
    <h2>规则助手</h2>
    <p>本地工作台支持中英文政策查询、B001 双版本对照和申报追问。公开演示不连接本地知识库。</p>
    <a href="http://127.0.0.1:5173/" target="_blank" rel="noreferrer">打开本地工作台 ↗</a>
  </section>

  const prompts = caseId ? ['这次审核的依据是什么？','需要补充哪些材料？'] : version ? rules : topics
  return <section className="qa-chat" aria-label="规则助手">
    <header>
      <MessagesSquare size={22}/><h2>规则助手</h2>
      <button type="button" disabled={busy} onClick={reset}><RotateCcw size={14}/> 新话题</button>
    </header>
    <div className="qa-scope">
      <BookOpen size={16}/>
      <label>咨询范围<select disabled={busy} value={scope} onChange={e => {
        setScope(e.target.value); setRunId(''); setRuns([]); reset()
      }}>
        <option value="">TikTok Shop 美国站 · 公开政策</option>
        <option value="3.1">B001 3.1 · 商品申报规则</option>
        <option value="3.0">B001 3.0 · 商品申报规则</option>
        {submissionIds.map(id => <option key={id} value={'case:'+id}>我的申报 · {id}</option>)}
      </select></label>
      {runs.length > 0 && <label>审核记录<select disabled={busy} value={runId}
        onChange={e => { setRunId(e.target.value); reset() }}>
        {runs.map(r => <option key={r.run_id} value={r.run_id}>B001 {r.rule_version} · {r.run_id}</option>)}
      </select></label>}
    </div>
    <div className="qa-log" ref={log} role="log">
      {!history.length && !busy && <div className="qa-welcome">
        <h3>{caseId ? '一起核对这次审核的依据' : version ? '查询 B001 '+version+' 的申报要求' : '想了解哪项商品政策？'}</h3>
        <p>{caseId ? '根据所选记录的审核结论与命中条款查询。' : version ? '练习市场 Q · 可充电桌面灯。切换版本可核对同一条款的变化。' : '用中文提问，展开引用查看英文政策。查询练习规则或自己的申报，请切换咨询范围。'}</p>
        {prompts.map(q => <button type="button" key={q} onClick={() => setInput(q)}>{q}<ArrowUpRight size={15}/></button>)}
      </div>}
      {history.map((item,i) => <Response key={i} item={item}/>)}
      {busy && <><div className="qa-user">{input}</div><p>正在核对条款…</p></>}
      {error && <p role="alert">{error}</p>}
    </div>
    <form onSubmit={submit}>
      <textarea aria-label="你的问题" rows={2} required maxLength={160} disabled={busy} value={input}
        onChange={e => setInput(e.target.value)} placeholder={history.length ? '继续追问，或点击新话题…' : '输入商品、材料或条款问题…'}
        onKeyDown={e => {
          if (e.key==='Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            e.currentTarget.form.requestSubmit()
          }
        }}/>
      <div><small>Enter 发送 · Shift + Enter 换行</small>
        <button className="button primary" aria-label={history.length ? '继续追问' : '查询依据'}
          disabled={!input.trim() || busy || !!(caseId && !runId)}><Send size={15}/>发送</button>
      </div>
    </form>
    <footer>查询会带上上一条问题。中文要点为预编摘要，AI 解读需启用百炼。需要人工帮助可在下方提交工单。</footer>
  </section>
}
