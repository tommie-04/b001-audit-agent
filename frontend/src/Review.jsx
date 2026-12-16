import { explain, fields, issueText, clause, states, caseLabel } from './display'
import { comparisonNote } from './compare'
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
} from 'lucide-react'
import { TraceOverview, TraceRows } from './Trace'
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
export const stateNames = states
function Badge({ result, state }) {
  const [name, Icon] = (state === 'error' ? null : verdicts[result?.label]) || [
    stateNames[state] || '等待运行',
    CircleHelp,
  ]
  const label = result?.applicability === 'not_applicable' ? '规则不适用' : name
  return (
    <span className={'badge ' + (result?.label || 'neutral')}>
      <Icon size={14} />
      {label}
    </span>
  )
}
export function Comparison({ data, onEvidence, onRetry, onTrace, merchant }) {
  const note = merchant ? null : comparisonNote(data.runs)
  return (
    <section>
      <div className="section-title content-title">
        <div>
          <h2>{merchant ? '审核进度与结果' : '规则版本对照'}</h2>
          <p>{merchant ? '查看本次申报的机器初审结果及原因。' : '同一份申报与材料，按指定版本分别判定。'}</p>
        </div>
        <span className="subtle">
          <Layers2 size={15} />
          {Object.keys(data.runs).length} 个版本
        </span>
      </div>
      {note && <p className="comparison-note">{note}</p>}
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
                  {(!merchant && run.issue) ||
                    (run.state === 'error' && (merchant ? '审核暂未完成，请稍后查看或重试。' : explain(res?.reason) || '执行失败，未产生业务判定。')) ||
                    explain(res?.reason) ||
                    (run.connection === 'retrying'
                      ? '事件流已中断，正在续接…'
                      : '等待服务返回判定与证据。')}
                </p>
              </div>
              <div className="clause-row">
                <span className="field-label">决定性条款</span>
                <div>
                  {res?.clause_ids?.length
                    ? res.clause_ids.map((x) => <code key={x}>{clause(x)}</code>)
                    : '—'}
                </div>
              </div>
              <footer>
                <span>
                  规则适用性{' '}
                  <strong>{applicability[res?.applicability] || '—'}</strong>
                </span>
                {onRetry && (run.issue || (run.state === 'error' && data.keys)) ? (
                  <button onClick={() => onRetry(v)} className="text-button">
                    <RotateCcw size={14} />
                    {run.issue ? '重试' : '重新审核'}
                  </button>
                ) : onEvidence && (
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
              {!merchant && run.state === 'completed' && !run.evidence?.length && res && (
                <p className="caption">本次无取证记录（预检可直接结束）。</p>
              )}
              {onTrace && run.run_id && !data.preview && (
                <button
                  className="text-button trace-link"
                  onClick={() => onTrace(v)}
                >
                  追溯执行记录 ↗
                </button>
              )}
              {!merchant && res?.error_code && <p className="error">{issueText(res.error_code)}</p>}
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
function factValue(fact) {
  if (fact.observed_text) return explain(fact.observed_text)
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
  const [field, setField] = useState(() => {
    const basis =
      data.runs &&
      Object.values(data.runs).find((r) => r.run_id === evidence.run_id)?.result
    const preferred = basis?.clause_ids?.includes('B001.2') ? 'carrier' : null
    const linked = facts.findIndex((f) => f.bbox && f.kind === preferred)
    return linked >= 0 ? linked : facts.findIndex((f) => f.bbox)
  })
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
                  {fields[fact.kind] || '其他信息'}{facts.some((f,j)=>j!==i && f.kind===fact.kind) &&
                    ' · 第 '+(1+facts.slice(0,i).filter(f=>f.kind===fact.kind).length)+' 处'}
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
        {selectedFact?.confidence != null && <strong>OCR 置信度 {(selectedFact.confidence * 100).toFixed(1)}%　</strong>}
        {data.preview
          ? '预览使用材料示意图。运行示例后可查看原图及证据区域。'
          : !evidence.evidence_id
            ? '仅查看原始材料，未关联审核证据。'
            : box
              ? '标注位置按原图比例显示。'
              : '本条证据引用整页材料。'}
      </div>
    </div>
  )
}
export function Evidence({ data, version, onVersion, token, initialChoice }) {
  const run = data.runs[version]
  const result = run?.result
  const entries = run?.evidence?.length
    ? run.evidence
    : run?.run_id
      ? data.materials.map((m) => ({
          ...m,
          run_id: run.run_id,
          sourceKey: `${run.run_id}:${m.material_id}:${m.page_index}`,
          observation: '源材料 · 暂无证据',
        }))
      : []
  const [choice, setChoice] = useState(
    initialChoice || result?.evidence_ids?.[0] || '',
  )
  const selected =
    entries.find((e) => (e.evidence_id || e.sourceKey) === choice) || entries[0]
  return (
    <section>
      <div className="section-title content-title">
        <div>
          <h2>源页复核</h2>
          <p>
            {caseLabel(data)}　
            {result?.clause_ids?.map(clause).join('、')}
          </p>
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
                key={e.evidence_id || e.sourceKey}
                onClick={() => setChoice(e.evidence_id || e.sourceKey)}
                className={
                  'evidence-item ' + (e === selected ? 'selected' : '')
                }
              >
                <span className="evidence-title">
                  <ScanLine size={17} />
                  {sourceName(data, e)}
                  <small>第 {e.page_index} 页</small>
                </span>
                <span>{explain(e.observation)}</span>
                <em>
                  {!e.evidence_id
                    ? '仅原图'
                    : result?.evidence_ids?.includes(e.evidence_id)
                      ? '判定引用'
                      : '已收集'}
                </em>
              </button>
            ))}
          </div>
          <ImagePane
            key={selected.evidence_id || selected.sourceKey}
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
export function Timeline({ data, version, onVersion, token, onEvidence }) {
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
    const timer = setTimeout(
      () => setLimit((n) => n + 1),
      events.length > 20 ? 160 : 300,
    )
    return () => clearTimeout(timer)
  }, [playing, limit, events.length])
  const items = limit === null ? events : events.slice(0, limit)
  return (
    <section>
      <div className="section-title content-title">
        <div>
          <h2>审核执行记录</h2>
          <p>{caseLabel(data)}</p>
        </div>
        <VersionSelect
          version={version}
          versions={Object.keys(data.runs)}
          change={onVersion}
        />
      </div>
      {!data.preview && run.run_id && (
        <TraceOverview
          key={run.run_id}
          data={data}
          version={version}
          token={token}
        />
      )}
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
        <TraceRows
          materials={data.materials}
          key={run.run_id || version}
          items={items}
          events={events}
          run={run}
          preview={data.preview}
          onEvidence={(id) => onEvidence(version, id)}
        />
        {!items.length && <p className="empty">等待事件…</p>}
      </div>
    </section>
  )
}
