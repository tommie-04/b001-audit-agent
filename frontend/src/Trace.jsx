import {explain, fields as fieldNames, clause, issueText, when, machine} from './display'
import {roles} from './preview'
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
const visionModes = {ocr:'本地文字识别',live:'视觉模型识别',scripted:'示例识别结果'}
const validation = {
  kind:'字段名称不在允许范围内',bbox:'标注区域超出图片范围',bbox_required:'缺少原图位置',
  field_count_or_summary:'识别项数量或概述不符合要求',field_keys:'缺少必要信息',
  duplicate_field:'同一对象重复返回了相同信息',subject_id:'无法确定信息属于哪个对象',
  material_role:'识别内容与材料类型不符',observed_text_length:'原文长度异常',
  observed_text_required:'未提供可核对的原文',value_not_in_text:'识别值与原文不符',
  missing_void_flag:'缺少作废状态',state:'未能判断可读性',value:'识别值格式不符合要求',
  observed_text:'原文格式异常',field_contract:'识别项格式异常',response_contract:'识别结果格式异常',
}
const descriptions = {
  run_created:'已按本次申报选择的规则版本建立审核任务。',queued:'等待后台开始审核。',
  dispatched:'审核任务已送入处理队列。',attempt_started:'后台已接收任务，开始核对商品信息。',
  attempt_interrupted:'上次执行中断，系统将尝试恢复。', agent_started:'开始查找审核条款和商品材料。',
  agent_finished:'本轮取证流程结束。',model_started:'根据已有材料和审核要求选择下一步操作。',
  turn_started:'核对当前审核进度。',turn_finished:'本轮处理结束。',host_reminder:'提醒审核助手继续核对剩余材料。',
  inspection_replayed:'已读取此前保存的识别结果。',budget_exhausted:'达到本次允许的最大调用次数。',
}
function EventDetails({event,d,materials,ids}) {
  const material=materials?.find(m=>m.material_id===d.material_id && (!d.page_index||m.page_index===d.page_index))
  const parts=[
    d.rule_version && 'B001 v'+d.rule_version,
    material && roles[material.role],
    d.page_index!=null && '第 '+d.page_index+' 页',
    d.material_count!=null && '材料 '+d.material_count+' 页',
    d.remaining_pages!=null && '剩余 '+d.remaining_pages+' 页',
    d.permission && (d.permission==='granted'?'允许访问':'访问被拒绝'),
    d.method==='hybrid' && '关键词与语义混合检索',
    d.model||d.vision_model||d.response_model,
    d.total_tokens!=null && '消耗 '+d.total_tokens+' tokens',
    d.calls!=null && '调用 '+d.calls+' 次',
    d.budget!=null && '调用上限 '+d.budget+' 次',
    d.choices?.length>0 && '下一步：'+d.choices.map(c=>tools[c.tool]||'检查材料').join('、'),
    event==='preflight_finished' && (d.preflight?'根据申报信息直接判定':'进入材料取证'),
    event==='evidence_ready' && '已保存 '+ids.length+' 条证据',
    d.ok!=null && (d.ok?'操作成功':'操作未完成'),
  ].filter(Boolean)
  return <>
    {descriptions[event] && <p>{descriptions[event]}</p>}
    {parts.length>0 && <p>{parts.join(' · ')}</p>}
    {!!d.field_states?.length && <ul className="trace-fields">{d.field_states.map((f,i)=>
      <li key={i}>{fieldNames[f.kind]||'材料信息'} · {{known:'已识别',missing:'缺失',unreadable:'无法辨认'}[f.state]||'待核实'}{f.located?' · 已定位':''}</li>)}</ul>}
  </>
}
const ms = (value) =>
  value == null ? '—' : `${Math.round(value * 100) / 100} ms`
const stages = {
  system: '任务管理',
  agent: '审核助手',
  model: '模型调度',
  tool: '工具',
  retrieval: '条款检索',
  vision: '读图',
  rule: '规则核验',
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
    'Token 用量':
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
      link.download = `审核执行记录-B001-v${version}.json`
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    } catch (err) {
      setError(err.message)
    }
  }
  return (
    <section className="trace-overview">
      <div className="trace-tools">
        <h3>运行概览 · B001 v{version}</h3>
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
      <p className="caption">总耗时包含排队时间。模型请求按调度模型统计，本地 OCR 不消耗模型 Token。未记录的指标显示为「—」。</p>
      {run.result && <div className="trace-verdict">
        <strong>初审 · {machine(run)}</strong>
        <span>{explain(run.result.reason)}</span>
        <small>{run.result.clause_ids?.map(clause).join('、')}</small>
      </div>}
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
                    <td>{r.result?.clause_ids?.map(clause).join('、') || '—'}</td>
                    <td>
                      {machine(r)}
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

export function TraceRows({ materials, items, events, run, onEvidence, preview }) {
  const [filter, setFilter] = useState({})
  const [fold, setFold] = useState(0)
  const fields = {
    stage: '阶段',
    event_type: '事件类型',
    status: '状态',
    attempt: '执行批次',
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
                    ? `第 ${v} 次`
                    : stages[v] || (key==='status'?states[v]:names[v]) || '其他'}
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
              <strong>{names[e.event] || '审核事件'}</strong>
              <span>
                {stages[d.stage]} {d.round ? ` · 第 ${d.round} 轮` : ''}{' '}
                {tools[d.tool] ||
                  (d.error_code && '需检查') ||
                  visionModes[d.vision_mode] ||
                  d.clause_ids?.map(clause).join('、') ||
                  ''}
              </span>
              <small>
                {['completed','rule_decided'].includes(e.event) && run.result ? machine(run) : states[d.status]} {timing != null && ms(timing)}
              </small>
              <ChevronDown size={14} />
            </summary>
            <div className="trace-description">
              <small>{[when(d.timestamp),d.attempt>0 && '第 '+d.attempt+' 次执行'].filter(Boolean).join(' · ')}</small>
              <EventDetails event={e.event} d={d} materials={materials} ids={ids}/>
              {d.error_code && <p className="error">{issueText(d.error_code)}</p>}
              {d.validation_reason && (
                <p className="error">
                  视觉字段校验失败
                  {d.field_index != null && ` · 第 ${d.field_index} 项`}
                  {fieldNames[d.field_kind] && ' · '+fieldNames[d.field_kind]}
                  {' · '}{validation[d.validation_reason] || '请核对本页材料'}
                </p>
              )}
              {d.below_threshold != null && (
                <p>
                  包装最长边 {d.below_threshold ? '小于' : '达到或超过'}{' '}
                  {d.threshold_mm} mm · B001.2
                </p>
              )}
              {d.clause_refs?.map((ref,index) => (
                <p key={ref.rank || ref.clause_id}>
                  第 {ref.rank ?? index+1} 条　{clause(ref.clause_id)} {ref.rule_version && ' · v'+ref.rule_version}
                  {ref.score!=null && ' · 相关度 '+Number(ref.score).toFixed(3)}
                </p>
              ))}
              {d.source_attempt != null && (
                <p>已恢复第 {d.source_attempt} 次执行时保存的材料</p>
              )}
              {['rule_decided', 'completed'].includes(e.event) &&
                run.result && (
                  <p>
                    {explain(run.result.reason)} {run.result.clause_ids?.map(clause).join('、')}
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

          </details>
        )
      })}
      {!!items.length && !filtered.length && (
        <p className="empty">没有匹配的事件</p>
      )}
    </>
  )
}
