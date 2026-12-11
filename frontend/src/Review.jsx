import React, { useEffect, useState } from 'react'
import {
  ArrowUpRight,
  Check,
  X,
  CircleHelp,
  FileImage,
  Layers2,
  ScanLine,
  ListTree,
  Play,
  RotateCcw,
  Pause,
  Terminal,
  ChevronDown,
} from 'lucide-react'
import { Diagram } from './Diagram'
import { request, runPath } from './client'
import { roles } from './preview'

const verdicts = {
  pass: ['通过', Check],
  reject: ['驳回', X],
  ambiguous: ['待复核', CircleHelp],
}
const applicability = {
  applicable: '适用',
  not_applicable: '不适用',
  unknown: '待确定',
}
export const stateNames = {
  queued: '排队中',
  collecting: '正在取证',
  evidence_ready: '证据已就绪',
  completed: '已完成',
  error: '执行失败',
}
function Badge({ result, state }) {
  const [name, Icon] = verdicts[result?.label] || [
    stateNames[state] || '等待运行',
    CircleHelp,
  ]
  return (
    <span className={'badge ' + (result?.label || 'neutral')}>
      <Icon size={14} />
      {name}
    </span>
  )
}
export function Comparison({ data, onEvidence, onRetry }) {
  return (
    <section>
      <div className="section-title content-title">
        <div>
          <h2>规则版本对照</h2>
          <p>同一份申报与材料，按指定版本分别判定。</p>
        </div>
        <span className="subtle">
          <Layers2 size={15} />
          {Object.keys(data.runs).length} 个版本
        </span>
      </div>
      <div className="cards">
        {Object.entries(data.runs).map(([v, run]) => {
          const res = run.result
          return (
            <article className="verdict" key={v}>
              <header>
                <div className="version">
                  <span className="rule-square">
                    <ListTree size={18} />
                  </span>
                  <h3>
                    B001 <small>/</small> <b>v{v}</b>
                  </h3>
                </div>
                <Badge result={res} state={run.state} />
              </header>
              <div className="decision">
                <span className="field-label">判定依据</span>
                <p>
                  {run.issue ||
                    res?.reason ||
                    (run.connection === 'retrying'
                      ? '事件流已中断，正在续接…'
                      : '等待服务返回判定与证据。')}
                </p>
              </div>
              <div className="clause-row">
                <span className="field-label">决定性条款</span>
                <div>
                  {res?.clause_ids?.length
                    ? res.clause_ids.map((x) => <code key={x}>{x}</code>)
                    : '—'}
                </div>
              </div>
              <footer>
                <span>
                  规则适用性{' '}
                  <strong>{applicability[res?.applicability] || '—'}</strong>
                </span>
                {run.issue ? (
                  <button onClick={() => onRetry(v)} className="text-button">
                    <RotateCcw size={14} />
                    重试
                  </button>
                ) : (
                  <button
                    className="text-button"
                    disabled={!run.evidence?.length}
                    onClick={() => onEvidence(v)}
                  >
                    复核证据
                    <ArrowUpRight size={15} />
                  </button>
                )}
              </footer>
              {res?.error_code && <p className="error">{res.error_code}</p>}
            </article>
          )
        })}
      </div>
    </section>
  )
}
export function VersionSelect({ version, change, versions }) {
  return (
    <div className="switch" aria-label="查看规则版本">
      {versions.map((v) => (
        <button
          key={v}
          className={v === version ? 'chosen' : ''}
          aria-pressed={v === version}
          onClick={() => change(v)}
        >
          v{v}
        </button>
      ))}
    </div>
  )
}
function sourceName(data, evidence) {
  const material = data.materials.find(
    (m) =>
      m.material_id === evidence.material_id &&
      m.page_index === evidence.page_index,
  )
  return roles[material?.role] || '材料原图'
}
const factLabels = {
  carrier: '标签载体',
  tag_connected: '附签连接',
  label_model: '标签型号',
  label_number: '标签编号',
  certificate_number: '证明编号',
  covered_models: '覆盖型号',
  valid_from: '有效起始日',
  valid_until: '有效截止日',
  label_void: '标签作废',
  certificate_void: '证明作废',
}
function factValue(fact) {
  if (fact.observed_text) return fact.observed_text
  if (fact.state === 'missing') return '缺失'
  if (fact.state === 'unreadable') return '无法辨认'
  if (Array.isArray(fact.value)) return fact.value.join('、')
  return (
    {
      attached_tag: '固定附签',
      outer_package: '外包装',
      true: '是',
      false: '否',
    }[fact.value] ?? String(fact.value)
  )
}
function ImagePane({ data, evidence, facts, token }) {
  const [field, setField] = useState(() => facts.findIndex((f) => f.bbox))
  const selectedFact = facts[field]
  const [image, setImage] = useState(null),
    [error, setError] = useState(''),
    [attempt, setAttempt] = useState(0)
  const [overlay, setOverlay] = useState(true)
  useEffect(() => {
    setError('')
    setImage(null)
    if (data.preview) return
    const controller = new AbortController()
    let url
    request(
      runPath(evidence.run_id) +
        '/materials/' +
        encodeURIComponent(evidence.material_id) +
        '?page_index=' +
        evidence.page_index,
      token,
      { signal: controller.signal },
    )
      .then((r) => r.blob())
      .then((blob) => {
        if (!controller.signal.aborted) {
          url = URL.createObjectURL(blob)
          setImage(url)
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(err.message)
      })
    return () => {
      controller.abort()
      if (url) URL.revokeObjectURL(url)
    }
  }, [
    data.preview,
    evidence.run_id,
    evidence.material_id,
    evidence.page_index,
    token,
    attempt,
  ])
  const box = selectedFact ? selectedFact.bbox : evidence.bbox
  return (
    <div className="image-pane">
      <div className="viewer-top">
        <span>
          <FileImage size={15} />
          {sourceName(data, evidence)} · 第 {evidence.page_index} 页
        </span>
        {data.preview ? (
          <span>示意图</span>
        ) : (
          box && (
            <label>
              <input
                type="checkbox"
                checked={overlay}
                onChange={(e) => setOverlay(e.target.checked)}
              />
              区域标注
            </label>
          )
        )}
      </div>
      {facts.length > 0 && (
        <div className="fact-picker">
          <label>
            核对字段
            <select
              value={field}
              onChange={(e) => setField(Number(e.target.value))}
            >
              <option value="-1">整页观测</option>
              {facts.map((fact, i) => (
                <option key={i} value={i}>
                  {factLabels[fact.kind] || fact.kind} · {fact.subject_id}
                </option>
              ))}
            </select>
          </label>
          {selectedFact && <span>{factValue(selectedFact)}</span>}
        </div>
      )}
      <div className={'viewer ' + (data.preview ? 'illustration' : '')}>
        {data.preview ? (
          <Diagram
            size={data.declaration.package_longest_edge_mm}
            certificate={sourceName(data, evidence) === '证明文件'}
          />
        ) : image ? (
          <div className="photo">
            <img src={image} alt={sourceName(data, evidence) + '原图'} />
            {box && overlay && (
              <i
                aria-label="证据区域"
                className="bbox"
                style={{
                  left: box[0] * 100 + '%',
                  top: box[1] * 100 + '%',
                  width: (box[2] - box[0]) * 100 + '%',
                  height: (box[3] - box[1]) * 100 + '%',
                }}
              />
            )}
          </div>
        ) : error ? (
          <div className="empty" role="alert">
            {error}
            <button className="button" onClick={() => setAttempt((a) => a + 1)}>
              重试读取
            </button>
          </div>
        ) : (
          <p className="empty">正在读取原图…</p>
        )}
      </div>
      <div className="caption">
        {data.preview
          ? '预览使用材料示意图。运行示例后可查看原图及证据区域。'
          : box
            ? '标注位置按原图比例显示。'
            : '本条证据引用整页材料。'}
      </div>
    </div>
  )
}
export function Evidence({ data, version, onVersion, token }) {
  const entries = data.runs[version]?.evidence || [],
    result = data.runs[version]?.result
  const [choice, setChoice] = useState('')
  const selected = entries.find((e) => e.evidence_id === choice) || entries[0]
  return (
    <section>
      <div className="section-title content-title">
        <div>
          <h2>源页复核</h2>
          <p>选择一条观测，核对材料页与判定引用。</p>
        </div>
        <VersionSelect
          version={version}
          versions={Object.keys(data.runs)}
          change={onVersion}
        />
      </div>
      {selected ? (
        <div className="evidence-grid">
          <div className="evidence-list">
            {entries.map((e) => (
              <button
                key={e.evidence_id}
                onClick={() => setChoice(e.evidence_id)}
                className={
                  'evidence-item ' + (e === selected ? 'selected' : '')
                }
              >
                <span className="evidence-title">
                  <ScanLine size={17} />
                  {sourceName(data, e)}
                  <small>第 {e.page_index} 页</small>
                </span>
                <span>{e.observation}</span>
                <em>
                  {result?.evidence_ids.includes(e.evidence_id)
                    ? '判定引用'
                    : '已收集'}
                </em>
              </button>
            ))}
          </div>
          <ImagePane
            key={selected.evidence_id}
            data={data}
            evidence={selected}
            facts={(data.runs[version]?.facts || []).filter((f) =>
              f.evidence_ids.includes(selected.evidence_id),
            )}
            token={token}
          />
        </div>
      ) : (
        <p className="empty">当前运行暂无证据。</p>
      )}
    </section>
  )
}
const eventNames = {
  queued: '审核任务入队',
  attempt_started: '开始执行审核',
  tool_started: '调用工具',
  tool_finished: '工具返回',
  evidence_ready: '证据已归档',
  completed: '审核完成',
  error: '审核执行失败',
}
const toolNames = {
  search_rules: '检索规则条款',
  list_materials: '获取材料清单',
  inspect_material: '检查材料内容',
}
export function Timeline({ data, version, onVersion }) {
  const events = data.events[version] || [],
    run = data.runs[version] || {}
  const [limit, setLimit] = useState(null),
    [playing, setPlaying] = useState(false)
  useEffect(() => {
    setLimit(null)
    setPlaying(false)
  }, [version, data.case_id])
  useEffect(() => {
    if (!playing) return
    if (limit >= events.length) {
      setPlaying(false)
      return
    }
    const timer = setTimeout(() => setLimit((n) => n + 1), 300)
    return () => clearTimeout(timer)
  }, [playing, limit, events.length])
  const items = limit === null ? events : events.slice(0, limit)
  return (
    <section>
      <div className="section-title content-title">
        <div>
          <h2>工具事件</h2>
          <p>按 SSE 序号查看取证过程与工具返回。</p>
        </div>
        <VersionSelect
          version={version}
          versions={Object.keys(data.runs)}
          change={onVersion}
        />
      </div>
      <div className="timeline">
        <header>
          <span>
            <Terminal size={17} />
            {items.length} / {events.length} 条事件
          </span>
          <button
            className="button small"
            disabled={!events.length}
            onClick={() => {
              if (playing) {
                setPlaying(false)
                return
              }
              if (limit === null || limit === events.length) setLimit(0)
              setPlaying(true)
            }}
          >
            {playing ? <Pause size={14} /> : <Play size={14} />}{' '}
            {playing ? '暂停' : '回放事件'}
          </button>
        </header>
        {run.connection === 'retrying' && (
          <p className="caption" role="status">
            连接已中断，正在从上次事件序号续接。
          </p>
        )}
        {items.map((e) => (
          <details className="event" key={e.id}>
            <summary>
              <code>#{String(e.id).padStart(2, '0')}</code>
              <i className={e.event === 'completed' ? 'done' : ''} />
              <strong>{eventNames[e.event] || e.event}</strong>
              <span>{toolNames[e.data.tool] || e.data.reason_code || ''}</span>
              <ChevronDown size={14} />
            </summary>
            <pre>{JSON.stringify(e.data, null, 2)}</pre>
          </details>
        ))}
        {!items.length && <p className="empty">等待事件…</p>}
      </div>
      {run.result && (
        <details className="trace">
          <summary>运行标识与规则摘要</summary>
          <dl>
            <dt>Trace ID</dt>
            <dd>{run.result.trace_id}</dd>
            <dt>Policy SHA256</dt>
            <dd>{run.result.policy_sha256}</dd>
            <dt>Reason code</dt>
            <dd>{run.result.reason_code}</dd>
          </dl>
        </details>
      )}
    </section>
  )
}
