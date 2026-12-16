import React, { useState } from 'react'
import {
  ArrowRight, BookOpen, Camera, Check, ClipboardList, FileCheck2,
  Headphones, Image, Plus, ScanLine,
  ShieldCheck, Wrench,
} from 'lucide-react'

const materials = [
  [Camera, '包装照片', '拍清包装全貌、商品型号和材料编号。'],
  [Image, '附签照片', '使用附签时，拍清标签内容和实际连接处。'],
  [FileCheck2, '证明文件', '保留编号、覆盖型号和有效期所在页。'],
]

export const portalPages = {
  submissions: ['我的申报', '查看当前浏览器提交的商品及其审核进度。', ClipboardList],
  support: ['咨询客服', '咨询申报退回、材料补充和规则适用问题。', Headphones],
  technical: ['技术支持', '排查上传、服务连接与审核进度问题。', Wrench],
  requirements: ['商品申报需求文档', '核对商品信息、材料要求和 B001 版本差异。', BookOpen],
  manual: ['人工审核', '处理证据不足的案件，定位机器驳回和执行失败的原因。', ShieldCheck],
  logs: ['Agent 日志', '按案件和规则版本追踪检索、读图和判定。', ScanLine],
  questions: ['商家问题', '查看商家的补件、规则和技术问题。', Headphones],
}

export function MerchantHome({ onCreate, onExample }) {
  return (
    <>
      <section className="portal-hero">
        <div className="portal-hero-copy">
          <span className="portal-eyebrow"><ShieldCheck size={16} /> 商品合规申报</span>
          <h2>提交商品，开始合规审核</h2>
          <p>填写商品信息，并上传包装、附签和证明材料。审核结束后可查看结论、适用规则和需要补充的材料。</p>
          <div className="actions">
            <button className="button portal-cta" onClick={onCreate}>
              <Plus size={17} /> 新建案件 <ArrowRight size={16} />
            </button>
            <button className="button portal-secondary" onClick={onExample}>示例案件</button>
          </div>
        </div>
        <section className="hero-checklist" aria-label="送审材料清单">
          <h3>送审材料清单</h3>
          {materials.map(([Icon, title, detail]) => (
            <div className="checklist-row" key={title}>
              <span className="portal-icon"><Icon size={19} /></span>
              <div><strong>{title}</strong><small>{detail}</small></div>
            </div>
          ))}
        </section>
      </section>
    </>
  )
}

export function Requirements({ onCreate, onExample }) {
  const [version, setVersion] = useState('3.1')
  const threshold = version === '3.0' ? 100 : 80
  return <div className="portal-content-grid">
    <section className="portal-panel">
      <h2>准备商品申报</h2>
      <dl className="portal-definition">
        <div><dt>商品信息</dt><dd>填写销售市场、品类、供电方式、申报型号、包装最长边与审核日期。</dd></div>
        <div><dt>B001 适用范围</dt><dd>Q 市场的可充电桌面灯。无法确认适用条件时，需补齐申报。</dd></div>
        <div><dt>材料规格</dt><dd>支持 PNG、JPEG 和未加密 PDF。单文件最多 10 MiB，合计最多 8 页，图片最长边 8192 像素。</dd></div>
      </dl>
      <h2>逐页检查材料</h2>
      <ul className="portal-checks">
        {materials.map(([, title, detail]) => <li key={title}><Check size={16} /><div><strong>{title}</strong><p>{detail}</p></div></li>)}
      </ul>
      <button className="button primary" onClick={onCreate}><Plus size={16} /> 开始申报</button>
    </section>
    <section className="portal-panel">
      <h2>B001 版本差异</h2>
      <div className="switch" aria-label="规则说明版本">
        {['3.0', '3.1'].map(item => <button key={item} aria-pressed={item === version}
          className={item === version ? 'chosen' : ''} onClick={() => setVersion(item)}>v{item}</button>)}
      </div>
      <p>包装最长边严格小于 <strong>{threshold} mm</strong> 且可确认附签已连接时，规则允许使用附签。达到门槛时，需使用外包装标签。</p>
      <div className="portal-note"><strong>90 mm 示例</strong><p>{version === '3.0' ? '若其余审核项均通过，这个尺寸允许使用已连接的附签。' : '这个尺寸使用附签会因 B001.2 被驳回。'}</p></div>
      <button className="text-button" onClick={onExample}>查看双版本示例 <ArrowRight size={16} /></button>
    </section>
  </div>
}

export function TechnicalSupport({ status, onConnect, navigate }) {
  return <div className="portal-content-grid">
    <section className="portal-panel">
      <h2>连接诊断</h2>
      <div className="portal-note" role="status"><strong>{status}</strong>
        <p>真实上传和运行需要本地 FastAPI 服务。遇到连接失败可检查服务地址、启动状态和 API 访问令牌。</p>
      </div>
      <button className="button primary" onClick={onConnect}>打开连接设置</button>
    </section>
    <section className="portal-panel">
      <h2>常见技术问题</h2>
      {[
        ['图片或 PDF 上传失败', '核对格式与文件大小。PDF 需未加密，使用本机 PDF 转换服务。'],
        ['审核进度长时间没更新', '重新打开我的申报查看当前状态。正在进行的审核可以按事件序号续读。'],
        ['审核显示执行失败', '记录案件 ID 和规则版本。管理员可打开 Agent 日志，检查工具超时或模型输出校验错误。'],
      ].map(([q, a]) => <details className="portal-faq" key={q}><summary>{q}</summary><p>{a}</p></details>)}
      <button className="text-button" onClick={() => navigate('support')}>转到咨询客服 <ArrowRight size={16} /></button>
    </section>
  </div>
}

const ticketKey = 'lensaudit:support-tickets'
export function readTickets() {
  try {
    const data = JSON.parse(localStorage.getItem(ticketKey))
    return Array.isArray(data) ? data : []
  } catch {
    return []
  }
}
export function saveTickets(data) {
  try { localStorage.setItem(ticketKey, JSON.stringify(data)) } catch { /* Browser storage is optional. */ }
}

export function SupportDesk({ tickets, onChange }) {
  const [filter, setFilter] = useState('all')
  const shown = tickets.filter(ticket => filter === 'all' || (filter === 'answered') === Boolean(ticket.reply))
  function reply(event, ticketId) {
    event.preventDefault()
    const answer = new FormData(event.currentTarget).get('reply').trim()
    if (answer) onChange(tickets.map(ticket => ticket.id === ticketId ? { ...ticket, reply: answer } : ticket))
  }
  return <div className="portal-content-stack">
    <section className="portal-panel">
      <h2>商家咨询队列</h2>
      <p>演示工单和回复保存在当前浏览器。</p>
      <label className="portal-filter">处理状态
        <select value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="all">全部</option><option value="open">待回复</option><option value="answered">已回复</option>
        </select>
      </label>
      {shown.length === 0 && <p className="empty">当前没有符合条件的工单。</p>}
      {shown.map(ticket => <article className="portal-ticket" key={ticket.id}>
        <header><strong>{ticket.topic}</strong><span>{ticket.reply ? '已回复' : '待回复'}</span></header>
        <small>{new Date(ticket.created).toLocaleString('zh-CN')}{ticket.caseId && ' · 案件 ' + ticket.caseId}</small>
        <p>{ticket.text}</p>
        {ticket.reply && <div className="portal-note"><strong>管理员回复</strong><p>{ticket.reply}</p></div>}
        {!ticket.reply && <form className="portal-form" onSubmit={event => reply(event, ticket.id)}>
          <label>回复<textarea name="reply" required maxLength={1000} rows={3} /></label>
          <button className="button">保存回复</button>
        </form>}
      </article>)}
    </section>
  </div>
}

export function ReviewDeskGuide({ onSample }) {
  return <section className="portal-panel">
    <h2>复核检查项</h2>
    <ul className="portal-checks">
      <li><Check size={16} /><div><strong>待人工复核</strong><p>检查缺失字段和不可读区域，明确商家需要补交的材料。</p></div></li>
      <li><Check size={16} /><div><strong>机器驳回</strong><p>核对当前规则版本、决定性条款和原图中的实际标签位置。</p></div></li>
      <li><Check size={16} /><div><strong>执行失败</strong><p>查看 Agent 日志，确认失败步骤及是否可以重试。</p></div></li>
    </ul>
    <button className="text-button" onClick={onSample}>查看 90 mm 复核示例 <ArrowRight size={16} /></button>
  </section>
}
