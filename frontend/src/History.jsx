import React, { useEffect, useState } from 'react'
import { getCases } from './client'
import { stateNames } from './Review'
import { Modal } from './CaseForm'

const when = (time) =>
  time ? new Date(time).toLocaleString('zh-CN') : '创建时间未知'
export function History({ token, onOpen, onClose }) {
  const [page, setPage] = useState(1)
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState(null)
  useEffect(() => {
    const controller = new AbortController()
    setResult(null)
    getCases(token, page, controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setResult(value)
      })
      .catch((err) => {
        if (!controller.signal.aborted) setResult({ error: err.message })
      })
    return () => controller.abort()
  }, [token, page, retry])
  return (
    <Modal title="历史案件" onClose={onClose}>
      {!result && <p role="status">正在读取案件…</p>}
      {result?.error && (
        <p role="alert">
          {result.error}{' '}
          <button className="text-button" onClick={() => setRetry(retry + 1)}>
            重试
          </button>
        </p>
      )}
      {result?.items?.length === 0 && (
        <p className="empty">暂无历史案件，请先新建审核。</p>
      )}
      {result?.items?.map((item) => (
        <button
          className="archive"
          key={item.case_id}
          onClick={() => onOpen(item.case_id)}
        >
          <strong>
            {item.declaration.declared_model || '未填写型号'} ·{' '}
            {item.source === 'demo'
              ? '示例'
              : item.source === 'upload'
                ? '自主上传'
                : '旧案件'}
          </strong>
          <small>
            {when(item.created_at)} · {item.case_id}
          </small>
          {item.runs
            .map((r) => `v${r.rule_version} ${stateNames[r.state] || r.state}`)
            .join('  /  ') || '未启动'}
        </button>
      ))}
      <div className="actions">
        <button
          className="button"
          disabled={page === 1}
          onClick={() => setPage(page - 1)}
        >
          上一页
        </button>
        第 {page} 页
        <button
          className="button"
          disabled={!result?.has_more}
          onClick={() => setPage(page + 1)}
        >
          下一页
        </button>
      </div>
    </Modal>
  )
}

export function RunPicker({ data, onPick }) {
  return (
    data.history?.length > Object.keys(data.runs).length && (
      <div className="actions">
        {Object.entries(data.runs).map(([v, run]) => (
          <label key={v}>
            v{v} 历史运行
            <select
              value={run.run_id}
              onChange={(e) =>
                onPick(
                  v,
                  data.history.find((r) => r.run_id === e.target.value),
                )
              }
            >
              {data.history
                .filter((r) => r.rule_version === v)
                .map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    {when(r.created_at)} · {r.run_id.slice(0, 8)}
                  </option>
                ))}
            </select>
          </label>
        ))}
      </div>
    )
  )
}

export function RecentCases({ token, onOpen }) {
  const [entries, setEntries] = useState([])
  useEffect(() => {
    const controller = new AbortController()
    setEntries([])
    getCases(token, 1, controller.signal).then(page => {
      if (!controller.signal.aborted && Array.isArray(page.items)) setEntries(page.items.slice(0, 3))
    }).catch(() => {})
    return () => controller.abort()
  }, [token])
  if (!entries.length) return null
  return <section className="recent-cases">
    <h2>最近审核</h2>
    {entries.map(item => <button type="button" key={item.case_id} onClick={() => onOpen(item.case_id)}>
      <strong>{item.declaration?.declared_model || '未填写型号'} · {item.case_id.slice(0,8)}</strong>
      <span>{when(item.created_at)}</span>
      <span>{Object.values(item.runs.reduce((latest, r) => {
        latest[r.rule_version] ??= 'v' + r.rule_version + ' ' + (stateNames[r.state] || r.state)
        return latest
      }, {})).join(' / ') || '未启动'}</span>
    </button>)}
  </section>
}
