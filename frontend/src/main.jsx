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
import { Evaluation } from './Evaluation'
import { example, preview } from './preview'
import { createCase, getCase, launch, request, versions } from './client'
import { History, RunPicker } from './History'
import { ReviewHandoff, ReviewQueue } from './ReviewQueue'
import { RunMonitor, applyUpdate } from './RunMonitor'
import { Diagram } from './Diagram'
import { CaseForm, Modal } from './CaseForm'
import { Comparison, Evidence, Timeline } from './Review'
import './style.css'
import './workspace.css'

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
const roleKey = sessionKey + ':role'
const submissionKey = sessionKey + ':submissions'
const caseKey = role => sessionKey + ':' + role
function readSubmissions() {
  try {
    const items = JSON.parse(localStorage.getItem(submissionKey))
    return Array.isArray(items) ? items.filter(id => typeof id === 'string') : []
  } catch {
    return []
  }
}
function Hero({ data, busy, onDemo }) {
  const d = data.declaration
  return (
    <section className="hero">
      <div className="hero-content">
        <div className="hero-kicker">
          <Box size={15} />
          {data.preview
            ? '静态示例 · 已保存记录'
            : data.source === 'demo'
              ? '示例运行'
              : '当前审核案件'}
        </div>
        <h2>
          {d.declared_model || d.category || '未填写型号'}
          <span>
            {[d.power_mode, d.declared_model && d.category]
              .filter(Boolean)
              .join(' · ')}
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
  const [role, setRole] = useState(() => read(roleKey) || (hosted ? 'reviewer' : 'merchant'))
  const merchant = role === 'merchant'
  const [submissionIds, setSubmissionIds] = useState(readSubmissions)
  const [home, setHome] = useState(!hosted)
  const [opening, setOpening] = useState(() =>
    hosted ? null : read(caseKey(role)),
  )
  const [vision, setVision] = useState('')
  const [revision, setRevision] = useState(0)
  const requestedVersion = useRef(null)
  const submitting = useRef(false)
  const [data, setData] = useState(preview),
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
        if (!controller.signal.aborted) {
          setHealth(r.model_mode || 'online')
          setVision(r.vision_mode)
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setHealth('offline')
      })
    return () => controller.abort()
  }, [refresh])
  useEffect(() => {
    if (!opening) return
    const controller = new AbortController()
    getCase(token, opening, controller.signal)
      .then((item) => {
        if (controller.signal.aborted) return
        const runs = {}
        for (const run of item.runs) runs[run.rule_version] ??= run
        setRevision((n) => n + 1)
        setData({ ...item, history: item.runs, runs, events: {} })
        save(caseKey(role), item.case_id)
        setVersion(runs[requestedVersion.current] ? requestedVersion.current : Object.keys(runs)[0])
        requestedVersion.current = null
        setHome(false)
        setOpening(null)
        setError('')
        selectNav('overview')
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(err.message)
      })
    return () => controller.abort()
  }, [opening, token, refresh, role])
  async function startVersion(id, v, key) {
    setData((prev) =>
      prev.case_id !== id
        ? prev
        : {
            ...prev,
            keys: { ...prev.keys, [v]: key },
            runs: { ...prev.runs, [v]: { state: 'starting' } },
            events: { ...prev.events, [v]: [] },
          },
    )
    try {
      const run = await launch(id, v, key, token)
      update(id, v, { ...run, state: 'queued' })
    } catch (err) {
      update(id, v, { issue: err.message, state: 'not_started' })
    }
  }
  function openCase(id, v = null) {
    requestedVersion.current = v
    setModal(null)
    setError('')
    setOpening(id)
    setRefresh(n => n + 1)
  }
  function show(which) {
    setError('')
    setModal(which)
  }
  async function submit(draft, files, chosen) {
    if (hosted) {
      show('guide')
      return
    }
    if (submitting.current) return
    submitting.current = true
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
      save(caseKey(role), meta.case_id)
      if (draft) {
        const ids = [meta.case_id, ...submissionIds]
        setSubmissionIds(ids)
        try { localStorage.setItem(submissionKey, JSON.stringify(ids)) } catch { /* Browser storage is optional. */ }
      }
      setOpening(null)
      setHome(false)
      const runs = Object.fromEntries(
        Object.keys(meta.keys).map((v) => [v, {}]),
      )
      setData({ ...meta, source: draft ? 'upload' : 'demo', runs, events: {} })
      for (const [v, key] of Object.entries(meta.keys))
        startVersion(meta.case_id, v, key)
      setVersion(Object.keys(meta.keys)[0])
      setRetries({})
      setNav('overview')
      setModal(null)
    } catch (err) {
      setError(err.message)
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }
  function update(caseId, v, patch, event) {
    setData((prev) =>
      prev.case_id === caseId && prev.runs[v]
        ? applyUpdate(prev, v, patch, event)
        : prev,
    )
  }
  function selectNav(n) {
    setNav(n)
    window.scrollTo({ top: 0, behavior: 'instant' })
  }
  const [evidenceChoice, setEvidenceChoice] = useState(null)
  function viewEvidence(v, id = null) {
    setEvidenceChoice(id)
    setVersion(v)
    selectNav('evidence')
  }
  function viewPreview() {
    save(caseKey(role), null)
    setOpening(null)
    setHome(false)
    setData(preview)
    setVersion('3.0')
    setError('')
    selectNav('overview')
  }
  function returnHome() {
    viewPreview()
    setHome(true)
  }
  function switchRole(nextRole) {
    if (nextRole === role || busy) return
    setRole(nextRole)
    save(roleKey, nextRole)
    show(null)
    setOpening(null)
    selectNav('overview')
    if (nextRole === 'reviewer' && !data.preview && !home) {
      save(caseKey(nextRole), data.case_id)
      return
    }
    const otherCase = hosted ? null : read(caseKey(nextRole))
    setData(preview)
    setVersion('3.0')
    setHome(!hosted || nextRole === 'merchant')
    if (otherCase) openCase(otherCase)
  }
  const BookOpenOrSettings = hosted ? BookOpen : Settings2
  const activeVersion = data.runs[version] ? version : Object.keys(data.runs)[0]
  const title = nav === 'overview'
    ? merchant ? '商家申报' : home ? '管理员审核' : '审核工作台'
    : navs.find(n => n[0] === nav)[1]
  const isOffline = health === 'offline',
    modelLabel = hosted
      ? '静态演示'
      : {
          loading: '正在连接',
          scripted: '固定策略',
          live: '真实推理',
          offline: '服务离线',
        }[health] || '服务在线'
  return (
    <div className="shell">
      {!data.preview &&
        Object.entries(data.runs).map(
          ([v, run]) =>
            run.run_id && (
              <RunMonitor
                key={`${revision}-${run.run_id}-${retries[v] || 0}`}
                id={run.run_id}
                archived={data.history?.some(
                  (r) =>
                    r.run_id === run.run_id &&
                    ['completed', 'error'].includes(r.state),
                )}
                token={token}
                onChange={(patch, event) =>
                  update(data.case_id, v, patch, event)
                }
              />
            ),
        )}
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
          {navs.filter(([id]) => !merchant || id === 'overview').map(([id, label, Icon]) => (
            <button
              key={id}
              aria-current={id === nav ? 'page' : undefined}
              disabled={home && id !== 'overview'}
              className={id === nav ? 'active' : ''}
              onClick={() => selectNav(id)}
            >
              <Icon size={18} />
              {merchant ? '申报与结果' : label}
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
          <div className="entry-switch" role="group" aria-label="业务入口">
            <button className="button" aria-pressed={merchant} disabled={busy}
              onClick={() => switchRole('merchant')}>商家入口</button>
            <button className="button" aria-pressed={!merchant} disabled={busy}
              onClick={() => switchRole('reviewer')}>管理员入口</button>
          </div>
          <header className="page-heading">
            <div>
              <h1>{title}</h1>
              <p>
                {nav === 'overview'
                  ? merchant ? '提交商品材料，查看审核进度、结论和需补充的信息。' : '处理需复核的案件，查看判定依据、原图和 Agent Trace。'
                  : nav === 'evidence'
                    ? '按规则版本核对证据与源页。'
                    : '追踪每次审核的执行顺序。'}
              </p>
            </div>
            {hosted ? (
              <div className="actions">
                {merchant ? <button className="button" onClick={viewPreview}>查看示例结果</button> :
                  <button className="button" onClick={() => show('evaluation')}>评测快照</button>}
                <a
                  className="button primary"
                  href={projectUrl}
                  target="_blank"
                  rel="noreferrer"
                >
                  <ExternalLink size={15} />
                  项目文档
                </a>
              </div>
            ) : (
              <div className="actions">
                <button
                  className="button"
                  disabled={busy}
                  onClick={viewPreview}
                >
                  示例案件
                </button>
                <button
                  className="button"
                  disabled={busy}
                  onClick={() => show('history')}
                >
                  {merchant ? '我的申报' : '历史案件'}
                </button>
                {merchant ? (
                  <button className="button primary" disabled={busy} onClick={() => show('case')}>
                    <Plus size={16} />新建案件
                  </button>
                ) : (
                  <button className="button primary" onClick={returnHome}>返回复核队列</button>
                )}
              </div>
            )}
          </header>
          {!hosted && (
            <div className="mode-line">
              当前服务 · {modelLabel} ·{' '}
              {isOffline
                ? '无法连接 API'
                : {
                    ocr: '本地 OCR',
                    scripted: '仅限固定示例',
                    live: '在线视觉 · 图片将发送至模型服务',
                  }[vision] || '检测中'}
              <button className="text-button" onClick={() => show('evaluation')}>评测快照</button>
              <button
                className="text-button"
                onClick={() => setRefresh((n) => n + 1)}
              >
                重新连接
              </button>
            </div>
          )}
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
          {opening ? (
            <p className="empty">
              {error
                ? '案件读取失败，请重新连接或选择其他案件。'
                : '正在读取历史案件…'}
            </p>
          ) : home ? merchant ? (
            <section className="landing">
              <span>B001 / 商品合规</span>
              <h2>新建审核</h2>
              <p>
                填写商品申报，上传包装、附签与证明图片，按 3.0 或 3.1
                审核，支持双版本对照。
              </p>
              <button className="button primary" onClick={() => show(hosted ? 'guide' : 'case')}>
                上传材料 <ArrowRight size={16} />
              </button>
            </section>
          ) : (
            <>
              {!hosted && <ReviewQueue token={token} onOpen={openCase} />}
              <ReviewHandoff />
            </>
          ) : nav === 'overview' ? (
            <>
              <Hero data={data} busy={busy} onDemo={() => submit()} />
              <RunPicker
                data={data}
                onPick={(v, run) =>
                  setData((old) => ({
                    ...old,
                    runs: { ...old.runs, [v]: run },
                    events: { ...old.events, [v]: [] },
                  }))
                }
              />
              {!activeVersion && (
                <p className="empty">案件已保存，尚未启动审核。</p>
              )}
              {activeVersion && (
                <Comparison
                  data={data}
                  merchant={merchant}
                  onEvidence={merchant ? undefined : viewEvidence}
                  onTrace={merchant ? undefined : (v) => {
                    setVersion(v)
                    selectNav('events')
                  }}
                  onRetry={!merchant ? undefined : (v) => {
                    if (!data.runs[v].run_id && data.keys?.[v])
                      return startVersion(data.case_id, v, data.keys[v])
                    if (
                      !data.runs[v].issue &&
                      data.runs[v].state === 'error' &&
                      data.keys
                    )
                      return startVersion(data.case_id, v, crypto.randomUUID())
                    update(data.case_id, v, { issue: null })
                    setRetries((r) => ({ ...r, [v]: (r[v] || 0) + 1 }))
                  }}
                />
              )}
              {!merchant && (
                <>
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
                  <ReviewHandoff />
                </>
              )}
            </>
          ) : nav === 'evidence' ? (
            <Evidence
              initialChoice={evidenceChoice}
              data={data}
              version={activeVersion}
              onVersion={setVersion}
              token={token}
            />
          ) : (
            <Timeline
              token={token}
              onEvidence={viewEvidence}
              data={data}
              version={activeVersion}
              onVersion={setVersion}
            />
          )}
          {!hosted && !home && (
            <button className="text-button back" onClick={returnHome}>
              {merchant ? '返回商家首页' : '返回管理员首页'}
            </button>
          )}
        </main>
      </div>
      {modal === 'history' && (
        <History
          key={role}
          submissionIds={merchant ? submissionIds : undefined}
          token={token}
          onClose={() => setModal(null)}
          onOpen={openCase}
        />
      )}
      {modal === 'evaluation' && <Evaluation onClose={() => setModal(null)} />}
      {modal === 'case' && (
        <CaseForm
          token={token} live={vision === "live"}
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
