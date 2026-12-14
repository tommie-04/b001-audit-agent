import React, { useState } from 'react'
import { Download, ChevronDown } from 'lucide-react'
import { request, runPath } from './client'
import './trace.css'

const names = {
  run_created: '任务创建',
  queued: '审核任务入队',
  dispatched: '队列投递',
  attempt_started: '领取并开始执行',
  attempt_interrupted: '租约过期 · 执行中断',
  checkpoint_restored: '恢复证据检查点',
  preflight_finished: '适用性预检',
  rule_decided: '规则判定',
  agent_started: '进入取证循环',
  agent_finished: '结束取证循环',
  turn_started: '轮次开始',
  turn_finished: '轮次结束',
  model_started: '模型请求',
  model_finished: '模型响应',
  host_reminder: '宿主提醒',
  budget_exhausted: '工具预算耗尽',
  scope_checked: '工具权限检查',
  tool_started: '调用工具',
  tool_finished: '工具返回',
  materials_listed: '材料清单',
  inspection_replayed: '复用已保存观测',
  retrieval_finished: '规则检索',
  vision_finished: '材料识别',
  vlm_finished: '视觉模型响应',
  evidence_ready: '证据已归档',
  completed: '审核完成',
  error: '审核执行失败',
}
const tools = {
  search_rules: '检索规则条款',
  list_materials: '获取材料清单',
  inspect_material: '检查材料内容',
}
const states = { ok: '成功', running: '开始', error: '失败' }
const verdict = { pass: '通过', reject: '驳回', ambiguous: '待复核' }
const ms = (value) =>
  value == null ? '—' : `${Math.round(value * 100) / 100} ms`
const stages = {
  system: 'System',
  agent: 'Agent',
  model: 'Model',
  tool: 'Tool',
  retrieval: 'Retrieval',
  vision: 'Vision',
  rule: 'Rule',
}
const total = (events, kind) => events.filter((e) => e.event === kind).length
function metrics(events) {
  const terminal = events.find((e) => ['completed', 'error'].includes(e.event))
  const latest = (key) => events.findLast((e) => e.data[key] != null)?.data[key]
  const known = latest('schema_version') === 2
  const model = total(events, 'model_started')
  const vlm = total(events, 'vlm_finished')
  const tokens = events.filter(
    (e) =>
      ['model_finished', 'vlm_finished'].includes(e.event) &&
      e.data.total_tokens != null,
  )
  const mode = { scripted: '固定策略', live: '真实模型' }[latest('model_mode')]
  const vision = { ocr: 'OCR', live: 'VLM', scripted: '固定观测' }[
    latest('vision_mode')
  ]
  return {
    总耗时: ms(terminal?.data.duration_ms),
    'Agent 轮数': known ? total(events, 'turn_started') : '—',
    模型请求: known ? model : '—',
    工具调用: total(events, 'tool_started'),
    失败事件: known
      ? events.filter((e) => e.data.status === 'error').length
      : '—',
    重试: Math.max(0, total(events, 'attempt_started') - 1),
    Tokens:
      model + vlm && tokens.length === model + vlm
        ? tokens.reduce((n, e) => n + e.data.total_tokens, 0)
        : '—',
    配置: [mode, vision].filter(Boolean).join(' / ') || '未知',
    ...(vlm ? { 'VLM 请求': vlm } : {}),
  }
}

export function TraceOverview({ data, version, token }) {
  const [error, setError] = useState('')
  const run = data.runs[version]
  const events = data.events[version] || []
  const stats = metrics(events)
  async function download() {
    setError('')
    try {
      const response = await request(
        runPath(run.run_id) + '/trace?download=true',
        token,
      )
      const link = document.createElement('a')
      link.href = URL.createObjectURL(await response.blob())
      link.download = `trace-${run.run_id}.json`
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    } catch (err) {
      setError(err.message)
    }
  }
  return (
    <section className="trace-overview">
      <div className="trace-tools">
        <h3>运行概览 · B001 {version}</h3>
        <button
          className="button small"
          disabled={!run?.run_id}
          onClick={download}
        >
          <Download size={14} />
          导出 JSON
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="trace-metrics">
        {Object.entries(stats).map(([k, v]) => (
          <div key={k}>
            <small>{k}</small>
            <strong>{v}</strong>
          </div>
        ))}
      </div>
      <p className="caption">
        — 表示未提供数据。耗时含排队；模型请求指 LLM，Tokens 合计 LLM 与
        VLM；失败按事件计数，重试按 Worker 接管计数。
      </p>
      {Object.keys(data.runs).length > 1 && (
        <div className="compare-scroll">
          <table>
            <thead>
              <tr>
                <th>版本</th>
                <th>总耗时</th>
                <th>模型 / 工具</th>
                <th>命中条款</th>
                <th>结论</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(data.runs).map(([v, r]) => {
                const m = metrics(data.events[v] || [])
                return (
                  <tr key={v} className={v === version ? 'trace-current' : ''}>
                    <td>v{v}</td>
                    <td>{m['总耗时']}</td>
                    <td>
                      {m['模型请求']} / {m['工具调用']}
                    </td>
                    <td>{r.result?.clause_ids?.join(' · ') || '—'}</td>
                    <td>
                      {verdict[r.result?.label] ||
                        (r.state === 'error' ? '执行失败' : '—')}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export function TraceRows({ items, events, run, onEvidence, preview }) {
  const [filter, setFilter] = useState({})
  const [fold, setFold] = useState(0)
  const fields = {
    stage: '阶段',
    event_type: '事件类型',
    status: '状态',
    attempt: 'Attempt',
  }
  const filtered = items.filter((e) =>
    Object.entries(filter).every(([key, v]) => !v || String(e.data[key]) === v),
  )
  const spans = new Map(
    events.map((e) => [e.data.span_id, e.data.parent_span_id]),
  )
  function depth(id) {
    let n = 0
    while (id && n < 5) {
      n++
      id = spans.get(id)
    }
    return n
  }
  return (
    <>
      {!preview && (
        <div className="trace-tools filters">
          {Object.entries(fields).map(([key, label]) => (
            <select
              key={key}
              aria-label={label}
              value={filter[key] || ''}
              onChange={(e) => setFilter({ ...filter, [key]: e.target.value })}
            >
              <option value="">全部{label}</option>
              {[
                ...new Set(
                  events.map((e) => e.data[key]).filter((v) => v != null),
                ),
              ].map((v) => (
                <option key={v} value={v}>
                  {key === 'attempt'
                    ? `Attempt ${v}`
                    : names[v] || states[v] || stages[v] || v}
                </option>
              ))}
            </select>
          ))}
          <button
            className="text-button"
            onClick={() => {
              setFilter({})
              setFold((f) => f + 1)
            }}
          >
            重置并折叠
          </button>
        </div>
      )}
      {filtered.map((e) => {
        const d = e.data,
          ids = d.evidence_ids || (d.evidence_id ? [d.evidence_id] : [])
        const links = ids.filter((id) =>
          run.evidence?.some((row) => row.evidence_id === id),
        )
        const timing = d.duration_ms ?? d.elapsed_ms
        return (
          <details
            className="event trace-row"
            key={`${fold}-${e.id}`}
            data-state={d.status}
            style={{ '--depth': depth(d.parent_span_id) }}
          >
            <summary>
              <code>#{String(e.id).padStart(2, '0')}</code>
              <i
                className={
                  d.status === 'ok' || e.event === 'completed' ? 'done' : ''
                }
              />
              <strong>{names[e.event] || e.event}</strong>
              <span>
                {stages[d.stage]} {d.round ? ` · R${d.round}` : ''}{' '}
                {tools[d.tool] ||
                  d.error_code ||
                  d.vision_mode ||
                  d.clause_ids?.join(', ') ||
                  ''}
              </span>
              <small>
                {states[d.status]} {timing != null && ms(timing)}
              </small>
              <ChevronDown size={14} />
            </summary>
            <div className="trace-description">
              {d.timestamp && (
                <small>
                  {d.timestamp} · Attempt {d.attempt} ·{' '}
                  {d.parent_span_id || '根'} → {d.span_id}
                </small>
              )}
              {d.error_code && <p className="error">{d.error_code}</p>}
              {d.validation_reason && (
                <p className="error">
                  视觉字段校验失败
                  {d.field_index != null && ` · 第 ${d.field_index} 项`}
                  {d.field_kind && ` · ${d.field_kind}`}
                  {' · '}{d.validation_reason === 'kind' ? '字段名称不在允许范围内' : d.validation_reason}
                </p>
              )}
              {d.below_threshold != null && (
                <p>
                  包装最长边 {d.below_threshold ? '小于' : '达到或超过'}{' '}
                  {d.threshold_mm} mm · B001.2
                </p>
              )}
              {d.clause_refs?.map((ref) => (
                <p key={ref.rank || ref.clause_id}>
                  #{ref.rank ?? '—'} · {ref.clause_id} · v{ref.rule_version} ·
                  分数 {ref.score ?? '—'}
                </p>
              ))}
              {d.source_attempt != null && (
                <p>恢复自 Attempt {d.source_attempt}</p>
              )}
              {['rule_decided', 'completed'].includes(e.event) &&
                run.result && (
                  <p>
                    {run.result.reason} {run.result.clause_ids?.join(' · ')}
                  </p>
                )}
              {links.map((id, i) => (
                <button
                  className="text-button"
                  key={id}
                  onClick={() => onEvidence(id)}
                >
                  查看证据 {i + 1} ↗
                </button>
              ))}
            </div>
            <pre>{JSON.stringify(d.metadata || d, null, 2)}</pre>
          </details>
        )
      })}
      {!!items.length && !filtered.length && (
        <p className="empty">没有匹配的事件</p>
      )}
    </>
  )
}
