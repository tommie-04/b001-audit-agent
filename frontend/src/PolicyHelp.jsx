import React, { useEffect, useState } from 'react'
import { getCase, request } from './client'

export default function PolicyHelp({ token, hosted, submissionIds }) {
  const [caseId, setCaseId] = useState('')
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

  async function submit(event) {
    event.preventDefault()
    const field = event.currentTarget.elements.question
    const question = field.value.trim()
    if (!question || busy || (caseId && !runId)) return
    setBusy(true)
    setError('')
    try {
      const response = await request('/api/support/ask', token, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, previous: history[0]?.question, run_id: runId || null }),
      })
      const result = await response.json()
      setHistory([{ question, ...result }, ...history].slice(0, 5))
      field.value = ''
    } catch (e) {
      setError(e.message.includes('support_index_unavailable') ? '知识库暂不可用，请检查本地索引或提交工单。' : e.message)
    } finally { setBusy(false) }
  }

  return <section className="portal-panel">
    <h2>规则咨询</h2>
    <p>查询 TikTok Shop 美国站公开政策，或选取自己的申报，按当时的 B001 版本核对审核依据。两个来源独立查询。</p>
    {hosted ? <p>请在本地工作台使用知识库。公开演示不连接审核数据。</p> : <>
      <form className="portal-form" onSubmit={submit}>
        <label>咨询范围<select disabled={busy} value={caseId} onChange={e => {
          setCaseId(e.target.value); setRunId(''); setRuns([]); setHistory([]); setError('')
        }}>
          <option value="">TikTok Shop 美国站 · 公开政策</option>
          {submissionIds.map(id => <option key={id} value={id}>我的申报 · {id}</option>)}
        </select></label>
        {runs.length > 0 && <label>审核记录<select disabled={busy} value={runId}
          onChange={e => { setRunId(e.target.value); setHistory([]); setError('') }}>
          {runs.map(r => <option key={r.run_id} value={r.run_id}>B001 {r.rule_version} · {r.run_id}</option>)}
        </select></label>}
        <label>你的问题<input key={caseId+runId} name="question" required maxLength={160} disabled={busy}
          placeholder={caseId ? '这次审核命中了哪条规则？' : '电子产品经销商的进货发票有什么要求？'} /></label>
        <div className="actions">
          <button className="button primary" disabled={busy || !!(caseId && !runId)}>{busy ? '检索中…' : history.length ? '继续追问' : '查询依据'}</button>
          {history.length > 0 && <button type="button" disabled={busy} className="button" onClick={() => setHistory([])}>新话题</button>}
        </div>
      </form>
      {error && <p role="alert">{error}</p>}
      <div aria-live="polite">{history.map((item,i) => <article className="portal-ticket" key={history.length-i+item.question}>
        <strong>{item.question}</strong>
        {item.facts && <p>{item.facts}</p>}
        <p>{item.mode === 'generated' ? 'AI 解读' : '原文检索'} · {item.answer}</p>
        {item.sources.map((s,j) => <details key={j} className="portal-faq">
          <summary>[{j+1}] {s.matched && '命中 · '}{s.title} / {s.section} {s.page && '第 '+s.page+' 页'}</summary>
          <p style={{whiteSpace:'pre-wrap'}}>{s.context}</p>
          {s.url && <a href={s.url} target="_blank" rel="noreferrer">查看官方原文 ↗ · 收录于 {s.retrieved.slice(0,10)}</a>}
        </details>)}
      </article>)}</div>
    </>}
  </section>
}
