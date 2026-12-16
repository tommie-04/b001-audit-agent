import { caseLabel,runLabel,outcome,explain } from './display'
import React, { useEffect, useState } from 'react'
import { getCase, getCases } from './client'
import { Modal } from './CaseForm'

const pageSize = 10
export function History({ onClose, submissionIds, ...props }) {
  return (
    <Modal title={submissionIds === undefined ? '历史案件' : '我的申报'} onClose={onClose}>
      <CaseList {...props} submissionIds={submissionIds} />
    </Modal>
  )
}

export function CaseList({ token, onOpen, submissionIds, trace = false }) {
  const merchant = submissionIds !== undefined
  const [page, setPage] = useState(1)
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState(null)
  useEffect(() => {
    const controller = new AbortController()
    setResult(null)
    const signal = controller.signal
    const offset = (page - 1) * pageSize
    const request = merchant
      ? Promise.allSettled(submissionIds.slice(offset, offset + pageSize).map(id => getCase(token, id, signal)))
        .then(results => ({
          items: results.flatMap(result => result.status === 'fulfilled' ? [result.value] : []),
          missing: results.filter(result => result.status === 'rejected').length,
          has_more: submissionIds.length > offset + pageSize,
        }))
      : getCases(token, page, signal)
    request.then((value) => {
        if (!controller.signal.aborted) setResult(value)
      })
      .catch((err) => {
        if (!controller.signal.aborted) setResult({ error: err.message })
      })
    return () => controller.abort()
  }, [token, page, retry, merchant, submissionIds])
  return (
    <div className="portal-case-list">
      {!result && <p role="status">正在读取案件…</p>}
      {result?.error && (
        <p role="alert">
          {result.error}{' '}
          <button className="text-button" onClick={() => setRetry(retry + 1)}>
            重试
          </button>
        </p>
      )}
      {merchant && <p className="caption">显示从此浏览器提交的案件。</p>}
      {result?.missing > 0 && <p role="status">{result.missing} 条申报暂时无法读取。</p>}
      {result?.items?.length === 0 && (
        <p className="empty">{merchant ? '暂无可查看的申报。' : '暂无历史案件。'}</p>
      )}
      {result?.items?.filter(item => !trace || item.runs.length > 0).map((item) => (
        <button
          className="archive"
          key={item.case_id}
          onClick={() => onOpen(item.case_id)}
        >
          <strong>
            {caseLabel(item)}
          </strong>
          <small>{[item.source==='demo'?'示例':item.source==='upload'?'自主上传':'历史申报',
            item.declaration?.market && item.declaration.market+' 市场',item.declaration?.power_mode].filter(Boolean).join(' · ')}</small>
          {trace && <span className="portal-row-action">查看运行日志 →</span>}
          {item.runs
            .map((r) => `B001 v${r.rule_version} · ${outcome(r)}`)
            .join('  /  ') || '未启动'}
          {item.runs.filter(r=>r.reason && ['reject','ambiguous'].includes(r.label) && !r.decision)
            .map(r=><small key={r.run_id}>v{r.rule_version} · 初审说明　{explain(r.reason)}</small>)}
        </button>
      ))}
      {(page > 1 || result?.has_more) && <div className="actions">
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
      </div>}
    </div>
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
                .map((r,i) => (
                  <option key={r.run_id} value={r.run_id}>
                    {runLabel(r)} · 记录 {i+1}
                  </option>
                ))}
            </select>
          </label>
        ))}
      </div>
    )
  )
}
