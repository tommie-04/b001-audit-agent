import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Aperture,
  ArrowRight,
  Box,
  Check,
  ChevronRight,
  Files,
  FolderOpen,
  BookOpen,
  ExternalLink,
  LayoutDashboard,
  ListTree,
  LoaderCircle,
  Play,
  Plus,
  Radio,
  ScanLine,
  Settings2,
} from 'lucide-react'
import { example, preview } from './preview'
import { createCase, launch, request, versions, watchRun } from './client'
import { Diagram } from './Diagram'
import { CaseForm, Modal } from './CaseForm'
import { Comparison, Evidence, Timeline } from './Review'
import './style.css'

const navs = [
  ['overview', '审核工作台', LayoutDashboard],
  ['evidence', '材料与证据', ScanLine],
  ['events', '运行记录', ListTree],
]
const sessionKey = 'lensaudit:case'
const hosted =
  location.hostname === 'github.io' || location.hostname.endsWith('.github.io')
const projectUrl = 'https://github.com/tommie-04/b001-audit-agent#readme'
function read(key) {
  try {
    return sessionStorage.getItem(key)
  } catch {
    return null
  }
}
function save(key, value) {
  try {
    if (value === null) sessionStorage.removeItem(key)
    else sessionStorage.setItem(key, value)
  } catch {
    /* Browser storage is optional. */
  }
}
function fresh(meta) {
  return {
    ...meta,
    runs: Object.fromEntries(
      Object.keys(meta.keys).map((v) => [v, { state: 'queued' }]),
    ),
    events: {},
  }
}
function recover() {
  if (hosted) return preview
  try {
    const meta = JSON.parse(read(sessionKey))
    if (meta?.case_id && meta.keys && meta.materials && meta.declaration)
      return fresh(meta)
  } catch {
    /* A stale session resumes at the sample. */
  }
  return preview
}
function Monitor({ caseId, version, runKey, token, update }) {
  const updateRef = useRef(update)
  updateRef.current = update
  useEffect(() => {
    const controller = new AbortController(),
      signal = controller.signal
    const patch = (kind, value) => {
      if (!signal.aborted) updateRef.current(caseId, version, kind, value)
    }
    async function start() {
      const run = await launch(caseId, version, runKey, token, signal)
      patch('start', run)
      await watchRun({
        id: run.run_id,
        token,
        signal,
        onEvent: (e) => patch('event', e),
        onState: (s) => patch('state', s),
        onConnection: (c) => patch('connection', c),
      })
    }
    start().catch((err) => patch('issue', err.message))
    return () => controller.abort()
  }, [caseId, version, runKey, token])
  return null
}
function Hero({ data, busy, onDemo }) {
  const d = data.declaration
  return (
    <section className="hero">
      <div className="hero-content">
        <div className="hero-kicker">
          <Box size={15} />
          {data.preview ? '示例案件 · 历史记录' : '当前审核案件'}
        </div>
        <h2>
          {d.declared_model || d.category || '未填写型号'}
          <span>
            {d.declared_model
              ? [d.power_mode, d.category].filter(Boolean).join('')
              : ''}
          </span>
        </h2>
        <div className="hero-fields">
          <span>
            销售市场<b>{d.market || '—'}</b>
          </span>
          <span>
            包装最长边
            <b>
              {d.package_longest_edge_mm
                ? d.package_longest_edge_mm + ' mm'
                : '—'}
            </b>
          </span>
          <span>
            审核日期<b>{data.review_date}</b>
          </span>
        </div>
        {data.preview ? (
          <button onClick={onDemo} disabled={busy} className="demo-button">
            {busy ? (
              <LoaderCircle className="spin" size={15} />
            ) : (
              <Play size={15} />
            )}
            {hosted ? '在本机运行' : '运行 90 mm 示例'}
          </button>
        ) : (
          <span className="case-id">CASE / {data.case_id}</span>
        )}
      </div>
      <div className="hero-diagram">
        <Diagram size={d.package_longest_edge_mm} />
        <span>包装尺寸示意</span>
      </div>
    </section>
  )
}
function App() {
  const [data, setData] = useState(recover),
    [nav, setNav] = useState('overview'),
    [version, setVersion] = useState('3.0')
  const [modal, setModal] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('')
  const [token, setToken] = useState(
    () =>
      read('lensaudit:token') ??
      (['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)
        ? 'audit-demo-local'
        : ''),
  )
  const [retries, setRetries] = useState({}),
    [health, setHealth] = useState('loading'),
    [refresh, setRefresh] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    if (hosted) return
    fetch('/health', { signal: controller.signal })
      .then((r) => {
        if (!r.ok) throw Error()
        return r.json()
      })
      .then((r) => {
        if (!controller.signal.aborted) setHealth(r.model_mode || 'online')
      })
      .catch(() => {
        if (!controller.signal.aborted) setHealth('offline')
      })
    return () => controller.abort()
  }, [refresh])
  function show(which) {
    setError('')
    setModal(which)
  }
  async function submit(draft, files, chosen) {
    if (hosted) {
      show('guide')
      return
    }
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const res = draft
        ? await createCase(token, draft, files)
        : await (
            await request('/api/demo/cases/90mm', token, { method: 'POST' })
          ).json()
      const meta = {
        ...(draft || example),
        ...res,
        keys: Object.fromEntries(
          (chosen || versions).map((v) => [v, crypto.randomUUID()]),
        ),
      }
      save(sessionKey, JSON.stringify(meta))
      setData(fresh(meta))
      setVersion(Object.keys(meta.keys)[0])
      setRetries({})
      setNav('overview')
      setModal(null)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  function update(caseId, v, kind, value) {
    setData((prev) => {
      if (prev.case_id !== caseId) return prev
      const old = prev.runs[v]
      if (kind === 'event') {
        const events = prev.events[v] || []
        if (events.some((e) => e.id === value.id)) return prev
        const state =
          { attempt_started: 'collecting', evidence_ready: 'evidence_ready' }[
            value.event
          ] || old.state
        return {
          ...prev,
          events: { ...prev.events, [v]: [...events, value] },
          runs: { ...prev.runs, [v]: { ...old, state } },
        }
      }
      const patch =
        kind === 'connection'
          ? { connection: value }
          : kind === 'issue'
            ? { issue: value }
            : kind === 'start'
              ? { run_id: value.run_id, issue: null }
              : value
      return { ...prev, runs: { ...prev.runs, [v]: { ...old, ...patch } } }
    })
  }
  function selectNav(n) {
    setNav(n)
    window.scrollTo({ top: 0, behavior: 'instant' })
  }
  function viewEvidence(v) {
    setVersion(v)
    selectNav('evidence')
  }
  function viewPreview() {
    save(sessionKey, null)
    setData(preview)
    setVersion('3.0')
    setError('')
    selectNav('overview')
  }
  const BookOpenOrSettings = hosted ? BookOpen : Settings2
  const activeVersion = data.runs[version] ? version : Object.keys(data.runs)[0]
  const title = navs.find((n) => n[0] === nav)[1]
  const isOffline = health === 'offline',
    modelLabel = hosted
      ? '静态演示'
      : {
          loading: '正在连接',
          scripted: 'Scripted 模式',
          live: 'Live 模式',
          offline: '服务离线',
        }[health] || '服务在线'
  return (
    <div className="shell">
      {!data.preview &&
        Object.entries(data.keys).map(([v, key]) => (
          <Monitor
            key={key + '-' + (retries[v] || 0)}
            caseId={data.case_id}
            version={v}
            runKey={key}
            token={token}
            update={update}
          />
        ))}
      <aside>
        <div className="brand">
          <span className="brand-mark">
            <Aperture size={27} strokeWidth={1.8} />
          </span>
          <div>
            <strong>棱审</strong>
            <small>LENS AUDIT</small>
          </div>
        </div>
        <div className="nav-label">工作空间</div>
        <nav aria-label="工作空间">
          {navs.map(([id, label, Icon]) => (
            <button
              key={id}
              aria-current={id === nav ? 'page' : undefined}
              className={id === nav ? 'active' : ''}
              onClick={() => selectNav(id)}
            >
              <Icon size={18} />
              {label}
              {id === nav && <i />}
            </button>
          ))}
        </nav>
        <div className="rail-bottom">
          <button
            className="settings"
            onClick={() => show(hosted ? 'guide' : 'settings')}
          >
            <BookOpenOrSettings size={18} />
            {hosted ? '本地运行指南' : '连接设置'}
          </button>
          <div className="system">
            <i className={isOffline ? 'offline' : ''} />
            {modelLabel}
          </div>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <span>
            <FolderOpen size={16} />
            工作空间
            <ChevronRight size={13} />
            <strong>{title}</strong>
          </span>
          <button
            className="mobile-settings"
            aria-label={hosted ? '本地运行指南' : '连接设置'}
            onClick={() => show(hosted ? 'guide' : 'settings')}
          >
            <BookOpenOrSettings size={17} />
          </button>
          <span className="top-right">
            <Radio size={14} />
            {hosted ? '公开演示' : '本地工作台'}
          </span>
        </header>
        <main>
          <header className="page-heading">
            <div>
              <h1>{title}</h1>
              <p>
                {nav === 'overview'
                  ? '查看案件申报、规则判定与可追溯证据。'
                  : nav === 'evidence'
                    ? '按规则版本核对证据与源页。'
                    : '追踪每次审核的执行顺序。'}
              </p>
            </div>
            {hosted ? (
              <a
                className="button primary"
                href={projectUrl}
                target="_blank"
                rel="noreferrer"
              >
                <ExternalLink size={15} />
                项目文档
              </a>
            ) : (
              <button className="button primary" onClick={() => show('case')}>
                <Plus size={16} />
                新建案件
              </button>
            )}
          </header>
          {error && !modal && (
            <div className="error-banner" role="alert">
              {error}
              <button
                className="text-button"
                onClick={() => show(hosted ? 'guide' : 'settings')}
              >
                连接设置
              </button>
            </div>
          )}
          {nav === 'overview' ? (
            <>
              <Hero data={data} busy={busy} onDemo={() => submit()} />
              <Comparison
                data={data}
                onEvidence={viewEvidence}
                onRetry={(v) =>
                  setRetries((r) => ({ ...r, [v]: (r[v] || 0) + 1 }))
                }
              />
              <div className="section-title content-title">
                <div>
                  <h2>审核明细</h2>
                </div>
              </div>
              <div className="shortcuts">
                {[
                  [
                    'evidence',
                    Files,
                    '材料与证据',
                    data.materials.length + ' 页源材料',
                  ],
                  [
                    'events',
                    ListTree,
                    '运行记录',
                    Object.values(data.events).reduce(
                      (n, arr) => n + arr.length,
                      0,
                    ) + ' 条运行事件',
                  ],
                ].map(([id, Icon, label, n]) => (
                  <button
                    key={id}
                    className="shortcut"
                    onClick={() => selectNav(id)}
                  >
                    <span className="shortcut-icon">
                      <Icon size={20} />
                    </span>
                    <div>
                      <strong>{label}</strong>
                      <small>{n}</small>
                    </div>
                    <ArrowRight size={16} />
                  </button>
                ))}
              </div>
            </>
          ) : nav === 'evidence' ? (
            <Evidence
              data={data}
              version={activeVersion}
              onVersion={setVersion}
              token={token}
            />
          ) : (
            <Timeline
              data={data}
              version={activeVersion}
              onVersion={setVersion}
            />
          )}
          {!data.preview && (
            <button className="text-button back" onClick={viewPreview}>
              返回历史示例
            </button>
          )}
        </main>
      </div>
      {modal === 'case' && (
        <CaseForm
          busy={busy}
          error={error}
          onClose={() => {
            if (!busy) setModal(null)
          }}
          onCreate={submit}
        />
      )}
      {modal === 'guide' && (
        <Modal title="在本机运行审核" onClose={() => setModal(null)}>
          <p className="guide-copy">
            公开演示展示一次已保存的 scripted
            审核。要上传材料、查看授权原图或重新运行两个规则版本，请按项目文档启动本机审核服务。
          </p>
          <p className="guide-copy">服务就绪后，在仓库根目录启动工作台。</p>
          <pre className="guide-command">
            {'npm ci --prefix frontend\nnpm --prefix frontend run dev'}
          </pre>
          <a
            className="button primary"
            href={projectUrl}
            target="_blank"
            rel="noreferrer"
          >
            打开项目文档
            <ExternalLink size={14} />
          </a>
        </Modal>
      )}
      {modal === 'settings' && (
        <Modal title="连接设置" onClose={() => setModal(null)}>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              const x = new FormData(e.currentTarget).get('token').trim()
              setToken(x)
              save('lensaudit:token', x)
              setRefresh((n) => n + 1)
              setModal(null)
              setError('')
            }}
          >
            <label>
              API 访问令牌
              <input
                name="token"
                type="password"
                autoComplete="off"
                defaultValue={token}
                required
              />
            </label>
            <p className="caption">
              令牌用于当前标签页的案件、事件流与材料请求。
            </p>
            <div className="settings-status">
              <span>服务状态</span>
              <strong>{modelLabel}</strong>
            </div>
            <button className="button primary">
              <Check size={15} />
              保存连接
            </button>
          </form>
        </Modal>
      )}
    </div>
  )
}
createRoot(document.getElementById('root')).render(<App />)
