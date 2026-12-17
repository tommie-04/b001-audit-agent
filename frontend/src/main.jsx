import {Gate, useFeed, useList, Account, Records, Directory, TicketBoard} from './Business'
import './business.css'
import PolicyHelp from "./PolicyHelp"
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
import { Evaluation, EvaluationCenter } from './Evaluation'
import { example, preview } from './preview'
import { createCase, getCase, launch, request, versions } from './client'
import { CaseList, History, RunPicker } from './History'
import { ReviewHandoff, ReviewQueue } from './ReviewQueue'
import {
  MerchantHome, Requirements, ReviewDeskGuide, SupportDesk, TechnicalSupport, portalPages,
  readTickets, saveTickets,
} from './PortalPages'
import { RunMonitor, applyUpdate } from './RunMonitor'
import { Diagram } from './Diagram'
import { CaseForm, Modal } from './CaseForm'
import { Comparison, Evidence, Timeline } from './Review'
import './style.css'
import './workspace.css'
import './portal.css'

const merchantNav = [
  ['overview', '商品申报', LayoutDashboard],
  ...['submissions', 'support', 'technical', 'requirements'].map(key => [key, portalPages[key][0], portalPages[key][2]]),
]
const reviewerNav = [
  ...['manual', 'logs', 'questions'].map(key => [key, portalPages[key][0], portalPages[key][2]]),
  ['evidence', '材料与证据', ScanLine], ['evaluation','评测中心',ListTree],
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
        {data.preview && onDemo ? (
          <button onClick={onDemo} disabled={busy} className="demo-button">
            {busy ? (
              <LoaderCircle className="spin" size={15} />
            ) : (
              <Play size={15} />
            )}
            {hosted ? '在本机运行' : '运行 90 mm 示例'}
          </button>
        ) : (
          <span className="case-id">{data.preview?'示例商品':data.shop_name||'未关联店铺'}</span>
        )}
      </div>
      <div className="hero-diagram">
        <Diagram size={d.package_longest_edge_mm} />
        <span>包装尺寸示意</span>
      </div>
    </section>
  )
}
function App({session}) {
  const feed=useFeed(session)
  const [parent,setParent]=useState(null)
  const [focus,setFocus]=useState('')
  const requestedRun=useRef(null)
  const caseKey = role => session ? 'portal-case:'+session.user.id : sessionKey+':'+role

  const [role, setRole] = useState(() => session?.user.role || read(roleKey) || 'merchant')
  const merchant = role === 'merchant'
  const [submissionIds, setSubmissionIds] = useState(session ? [] : readSubmissions)
  const owned=useList(session?.token,session&&merchant?'/api/cases?size=100':null,feed.stamp)
  useEffect(()=>{if(session&&owned.rows.items)setSubmissionIds(owned.rows.items.map(i=>i.case_id))},[owned.rows])
  const [home, setHome] = useState(!hosted || merchant)
  const [tickets, setTickets] = useState(session ? [] : readTickets)
  const [opening, setOpening] = useState(() =>
    hosted ? null : read(caseKey(role)),
  )
  const [vision, setVision] = useState('')
  const [revision, setRevision] = useState(0)
  const requestedVersion = useRef(null)
  const requestedPage = useRef('overview')
  const submitting = useRef(false)
  const [data, setData] = useState(preview),
    [nav, setNav] = useState('overview'),
    [version, setVersion] = useState('3.0')
  const [modal, setModal] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('')
  const [token, setToken] = useState(
    () =>
      session?.token ?? read('lensaudit:token') ??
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
        const picked = item.runs.find(r=>r.run_id===requestedRun.current)
        if(picked) runs[picked.rule_version]=picked
        requestedRun.current=null
        setRevision((n) => n + 1)
        setData({ ...item, history: item.runs, runs, events: {} })
        save(caseKey(role), item.case_id)
        setVersion(runs[requestedVersion.current] ? requestedVersion.current : Object.keys(runs)[0])
        requestedVersion.current = null
        setHome(false)
        setOpening(null)
        setError('')
        selectNav(requestedPage.current)
        requestedPage.current = 'overview'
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
  function openCase(id, v = null, page = 'overview', rid=null) {
    requestedRun.current=rid
    requestedPage.current = page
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
        ? await createCase(token, draft, files, parent)
        : await (
            await request('/api/demo/cases/90mm', token, { method: 'POST' })
          ).json()
      const meta = {
        ...(draft || example),
        shop_name:session?.user.shop_name,
        ...res,
        keys: Object.fromEntries(
          (chosen || versions).map((v) => [v, crypto.randomUUID()]),
        ),
      }
      setParent(null)
      save(caseKey(role), meta.case_id)
      if (draft) {
        const ids = [meta.case_id, ...submissionIds]
        setSubmissionIds(ids)
        try { if(!session) localStorage.setItem(submissionKey, JSON.stringify(ids)) } catch { /* Browser storage is optional. */ }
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
  const activeNav = nav === 'events' ? 'logs' : !merchant && nav === 'overview' ? (session && !home?'records':'manual') : nav
  const navigation = merchant ? merchantNav : session ? [
    ['manual','人工复核',ScanLine], ['records','审核记录',Files], ['questions','商家咨询',BookOpen],
    ['merchants','商家管理',LayoutDashboard], ['logs','Agent 日志',ListTree], ['errors','异常任务',Settings2],
    ['evidence','材料与证据',Box], ['evaluation','评测中心',ListTree]
  ] : reviewerNav
  const business={session,feed,onOpen:openCase}
  const showHeadingActions = merchant
    ? nav === 'overview' && !home
    : ['overview', 'manual', 'events', 'evidence'].includes(nav)
  const title = nav==='evaluation' ? '评测中心' : (session && nav==='overview' && !home && '申报详情') || (session && navigation.find(n=>n[0]===activeNav)?.[1]) || portalPages[activeNav]?.[0] || (nav === 'evidence' ? '材料与证据' : '商品申报')
  const subtitle = nav==='evaluation' ? '对照调度策略，核查原图取证与客服引用。' : (session && nav==='overview' && !home && '核对申报信息、适用规则和审核结果。') || ({submissions:'查看店铺提交的商品及其审核进度。',questions:'查看商家消息，回复问题并跟进处理状态。',records:'查看每次机器审核和人工决定。',merchants:'按店铺核对申报、驳回与咨询记录。',errors:'查看运行异常并重新执行。',manual:'核对待复核案件及商家申诉。'})[activeNav] || portalPages[activeNav]?.[1] || (nav === 'evidence'
    ? '按规则版本核对证据与源页。'
    : '上传商品材料，跟踪合规审核进度。')
  const create = () => {setParent(null);show(hosted ? 'guide' : 'case')}
  const openTrace = (id) => openCase(id, null, 'events')
  function sampleTrace() {
    viewPreview()
    selectNav('events')
  }
  function updateTickets(next) {
    setTickets(next)
    saveTickets(next)
  }
  const isOffline = health === 'offline',
    modelLabel = hosted
      ? '静态演示'
      : {
          loading: '正在连接',
          scripted: '固定策略',
          live: '本地 Qwen3 4B',
          offline: '服务离线',
        }[health] || '服务在线'
  return (
    <div className="shell portal-shell">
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
        <div className="nav-label">{merchant ? '商家中心' : '审核中心'}</div>
        <nav aria-label="工作空间">
          {navigation.map(([id, label, Icon]) => (
            <button
              key={id}
              aria-current={id === activeNav ? 'page' : undefined}
              disabled={home && id === 'evidence'}
              className={id === activeNav ? 'active' : ''}
              onClick={() => {
                setFocus('')
                if(session && id==='overview') returnHome()
                else if (id === 'logs' && !home) selectNav('events')
                else selectNav(id)
              }}
            >
              <Icon size={18} />
              {label}
              {id === activeNav && <i />}
            </button>
          ))}
        </nav>
        <div className="rail-bottom">
          {!session && <button
            className="settings"
            onClick={() => show(hosted ? 'guide' : 'settings')}
          >
            <BookOpenOrSettings size={18} />
            {hosted ? '本地运行指南' : '连接设置'}
          </button>}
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
          {!session && <button
            className="mobile-settings"
            aria-label={hosted ? '本地运行指南' : '连接设置'}
            onClick={() => show(hosted ? 'guide' : 'settings')}
          >
            <BookOpenOrSettings size={17} />
          </button>}
          <div className="portal-top-actions">
            {session ? <Account session={session} feed={feed} onNote={n=>{
              setFocus(n.target_id)
              if(n.kind==='ticket')selectNav(merchant?'support':'questions')
              else if(merchant)openCase(n.target_id)
              else selectNav(n.kind==='error'?'errors':'manual')
            }}/> : <>
            <span className="top-right"><Radio size={14} />{hosted ? '公开演示' : '本地工作台 · 演示角色'}</span>
            <div className="entry-switch" role="group" aria-label="演示登录">
              <button className="button" aria-pressed={merchant} disabled={busy}
                onClick={() => switchRole('merchant')}>商家登录</button>
              <button className="button" aria-pressed={!merchant} disabled={busy}
                onClick={() => switchRole('reviewer')}>管理员登录</button>
            </div></>}
          </div>
        </header>
        <main>
          <header className="page-heading">
            <div>
              <h1>{title}</h1>
              <p>{subtitle}</p>
            </div>
            {!showHeadingActions ? null : hosted ? (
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
                  onClick={() => merchant ? selectNav('submissions') : show('history')}
                >
                  {merchant ? '查看申报记录' : '历史案件'}
                </button>
                {merchant ? (
                  <button className="button primary" disabled={busy} onClick={create}>
                    <Plus size={16} />新建案件
                  </button>
                ) : !home && nav !== 'manual' && (
                  <button className="button primary" onClick={returnHome}>返回复核队列</button>
                )}
              </div>
            )}
          </header>
          {!hosted && !merchant && (
            <div className="mode-line">
              当前服务 · {modelLabel} ·{' '}
              {isOffline
                ? '无法连接 API'
                : {
                    ocr: 'PaddleOCR',
                    scripted: '仅限固定示例',
                  }[vision] || '检测中'}
              {!session && <button className="text-button" onClick={() => show('evaluation')}>评测快照</button>}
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
          ) : !merchant && nav==='evaluation' ? <EvaluationCenter onOpen={openCase} token={session?.token}/> : nav === 'submissions' ? (
            <section className="portal-panel">
              <h2>申报记录</h2>
              {hosted ? <p>公开演示提供已保存的审核示例。真实申报需连接本地服务。</p> :
                <CaseList token={token} submissionIds={session?undefined:submissionIds} onOpen={openCase} />}
              <div className="actions">
                <button className="button primary" onClick={create}><Plus size={16} /> 新建申报</button>
                <button className="button" onClick={viewPreview}>查看示例结果</button>
              </div>
            </section>
          ) : session && nav==='records' ? <Records {...business}/>
          : session && nav==='merchants' ? <Directory {...business}/>
          : session && nav==='errors' ? <Records {...business} queue="errors"/>
          : session && nav==='manual' ? <Records {...business} queue="pending"/>
          : session && nav==='questions' ? <TicketBoard {...business} focus={focus}/>
          : nav === 'requirements' ? (
            <Requirements onCreate={create} onExample={viewPreview} />
          ) : nav === 'technical' ? (
            <TechnicalSupport status={modelLabel} onConnect={() => show(hosted ? 'guide' : 'settings')} navigate={selectNav} />
          ) : nav === 'support' || nav === 'questions' ? (
            merchant ? <PolicyHelp cases={owned.rows.items} session={session} feed={feed} focus={focus} key={token+focus} hosted={hosted} token={token} submissionIds={submissionIds}
              tickets={tickets} onChange={updateTickets} /> : <SupportDesk tickets={tickets} onChange={updateTickets} />
          ) : nav === 'logs' ? (
            <section className="portal-panel">
              <h2>选择审核案件</h2>
              <p>日志记录调用顺序、材料证据、规则版本及异常原因。</p>
              {!hosted && <CaseList token={token} onOpen={openTrace} trace />}
              <button className="button" onClick={sampleTrace}><ListTree size={16} /> 查看示例日志</button>
            </section>
          ) : session && !merchant && home ? <Records {...business} queue="pending"/> : nav === 'manual' || (!merchant && home) ? (
            <div className="portal-content-grid portal-review-grid">
              <div className="portal-content-stack">
                {!hosted ? <ReviewQueue token={token} onOpen={openCase} /> :
                  <section className="portal-panel">
                    <h2>查看复核示例</h2>
                    <p>用 90 mm 附签案例查看驳回条款、原图证据和审核回放。</p>
                    <button className="button primary" onClick={viewPreview}>打开示例案件</button>
                  </section>}
                <ReviewHandoff />
              </div>
              <ReviewDeskGuide onSample={viewPreview} />
            </div>
          ) : home ? (
            <MerchantHome onCreate={create} onExample={viewPreview} />
          ) : nav === 'overview' ? (
            <>
              <Hero data={data} busy={busy} onDemo={session&&!merchant?null:()=>submit()} />
              {data.preview && <p className="caption">规则对照示例已确认附签连接。实际上传时，若只能读出标签文字，3.0 会转人工复核，3.1 可根据 90 mm 的包装尺寸驳回。</p>}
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
              {session && !data.preview && activeVersion && <Records key={data.runs[activeVersion]?.run_id}
                {...business} caseId={data.case_id} runIds={Object.values(data.runs).map(r=>r.run_id)}
                onResubmit={id=>{setParent(id);show('case')}}/>}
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
                  {!session && <ReviewHandoff />}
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
            <>
            <button className="text-button portal-back-link" onClick={() => selectNav('logs')}>‹ 返回日志列表</button>
            <Timeline
              token={token}
              onEvidence={viewEvidence}
              data={data}
              version={activeVersion}
              onVersion={setVersion}
            />
            </>
          )}
          {!hosted && !home && nav === 'overview' && (
            <button className="text-button back" onClick={returnHome}>
              {merchant ? '返回商家首页' : '返回管理员首页'}
            </button>
          )}
        </main>
      </div>
      {modal === 'history' && (
        <History
          key={role}
          submissionIds={merchant&&!session ? submissionIds : undefined}
          token={token}
          onClose={() => setModal(null)}
          onOpen={openCase}
        />
      )}
      {modal === 'evaluation' && <Evaluation onClose={() => setModal(null)} />}
      {modal === 'case' && (
        <CaseForm
          token={token} canSuggest={vision === "ocr"} shop={session?.user.shop_name}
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
            公开演示使用已保存的审核记录。上传材料、查看原图或重新审核需要在自己的电脑上启动前后端服务。
          </p>
          <p className="guide-copy">如果本机服务已经启动，可直接打开默认端口 5173 的工作台。</p>
          <a className="button primary" href="http://127.0.0.1:5173/" target="_blank" rel="noreferrer">
            打开本地工作台 <ExternalLink size={14} />
          </a>
          <p className="guide-copy">如果只启动了后端，在仓库根目录运行以下命令启动前端。</p>
          <pre className="guide-command">
            {'npm ci --prefix frontend\nnpm --prefix frontend run dev'}
          </pre>
          <a
            className="button"
            href={projectUrl}
            target="_blank"
            rel="noreferrer"
          >
            打开项目文档
            <ExternalLink size={14} />
          </a>
        </Modal>
      )}
      {modal === 'settings' && session && <Modal title="账号" onClose={()=>setModal(null)}><button className="button" onClick={session.logout}>退出登录</button></Modal>}
      {modal === 'settings' && !session && (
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
createRoot(document.getElementById('root')).render(hosted || import.meta.env.VITE_FIXTURE_UI === '1'
  ? <App /> : <Gate>{session=><App key={session.user.id} session={session}/>}</Gate>)
