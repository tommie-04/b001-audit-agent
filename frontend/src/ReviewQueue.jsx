import { caseLabel, explain } from './display'
import React, { useEffect, useState } from 'react'
import { getCases, request, runPath } from './client'

function latestRuns(runs) {
  return runs.filter((run, index) =>
    runs.findIndex(r => r.rule_version === run.rule_version) === index)
}

function entryKind(run) {
  if (run.state === 'error') return 'errors'
  if (run.state !== 'completed') return null
  if (run.result?.label === 'ambiguous') return 'manual'
  if (run.result?.label === 'reject') return 'rejected'
  return null
}

const labels = { manual: '待人工复核', rejected: '机器驳回', errors: '执行失败' }

export function ReviewQueue({ token, onOpen }) {
  const [filter, setFilter] = useState('manual')
  const [page, setPage] = useState(1)
  const [reload, setReload] = useState(0)
  const [view, setView] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setView(null)
    async function load() {
      const cases = await getCases(token, page, signal)
      const attempts = cases.items.flatMap(item => latestRuns(item.runs)
        .filter(run => ['completed', 'error'].includes(run.state))
        .map(async run => {
          const detail = await (await request(runPath(run.run_id), token, { signal })).json()
          return { item, run: { ...run, ...detail }, kind: entryKind(detail) }
        }))
      const results = await Promise.allSettled(attempts)
      if (signal.aborted) return
      setView({
        records: results.flatMap(result => result.status === 'fulfilled' && result.value.kind ? [result.value] : []),
        missing: results.filter(result => result.status === 'rejected').length,
        more: cases.has_more,
      })
    }
    load().catch(error => { if (!signal.aborted) setView({ error: error.message }) })
    return () => controller.abort()
  }, [token, page, reload])

  const visible = view?.records?.filter(record => record.kind === filter)
  return <section className="landing review-queue">
    <h2>人工复核队列</h2>
    <div className="actions">
      {Object.entries(labels).map(([key, label]) =>
        <button type="button" key={key} className={'button' + (filter === key ? ' primary' : '')}
          aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>)}
      <button type="button" className="text-button" onClick={() => setReload(n => n + 1)}>刷新队列</button>
    </div>
    {!view && <p role="status">正在读取审核结果…</p>}
    {view?.error && <p role="alert">{view.error}</p>}
    {view?.missing > 0 && <p role="status">{view.missing} 条结果暂时无法读取，请刷新后重试。</p>}
    {visible?.length === 0 && <p className="empty">这一页暂无{labels[filter]}案件。</p>}
    {visible?.map(({ item, run }) => (
      <button type="button" className="archive" key={run.run_id}
        onClick={() => onOpen(item.case_id, run.rule_version)}>
        <strong>{caseLabel(item)} · B001 v{run.rule_version}</strong>
        <small>{explain(run.result?.reason) || '审核执行异常，可在运行记录定位失败步骤。'}</small>
      </button>
    ))}
    <div className="actions queue-pagination">
      <button className="button" disabled={page === 1} onClick={() => setPage(n => n - 1)}>上一页</button>
      <span>案件第 {page} 页</span>
      <button className="button" disabled={!view?.more} onClick={() => setPage(n => n + 1)}>下一页</button>
    </div>
  </section>
}

export function ReviewHandoff() {
  return <section className="review-handoff">
    <h2>人工复核后的业务流程</h2>
    <p>审核员确认通过、驳回或补件后，平台保存结论和理由，商家回到原申报即可查看。商家停留在页面时，平台也可以用 SSE 推送状态。下次打开则从已保存的结果读取。</p>
  </section>
}
