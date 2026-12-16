import { explain,states } from './display'
import React, { useState } from 'react'
import { Modal } from './CaseForm'
import data from './b001-eval.json'

const names = { pass: '通过', reject: '拒绝', ambiguous: '待复核', applicable: '适用', not_applicable: '不适用', unknown: '未知' }
const verdict = (label, scope) => [names[label] || '无结论', names[scope] || '未知'].join(' · ')
const seconds = n => n == null ? '—' : (n/1000).toFixed(2) + ' s'

export function Evaluation({ onClose }) {
  const [view, setView] = useState('all')
  const visible = data.results.filter(r => {
    if (view === 'issues') return !r.correct || r.localized < r.readable
    return view === 'all' || r.version === view
  })
  return <Modal title="B001 评测快照" onClose={onClose}>
    <section className="evaluation">
      <p>公开开发集 · 已测 {data.units} / {data.public_units} 个审核单元</p>
      <p className="caption">各版本分别使用公开材料。总览按审核单元统计，筛选仅影响下方明细。</p>
      <dl>
        {[
          ['结论与适用性均正确', data.correct + ' / ' + data.units],
          ['工具成功', data.tools_ok + ' / ' + data.tools],
          ['可读文本匹配', data.matched + ' / ' + data.readable],
          ['文本及定位命中', data.localized + ' / ' + data.readable],
          ['运行 P50 / P95', seconds(data.p50_ms) + ' / ' + seconds(data.p95_ms)],
          ['模型总 tokens', data.tokens?.toLocaleString('en-US') ?? '—'],
        ].map(([title, value]) => <div key={title}><dt>{title}</dt><dd>{value}</dd></div>)}
      </dl>
      <p className="caption">定位命中要求同材料、同页、规范化文本一致，证据框 IoU ≥ 0.5。耗时统计包含 {data.timed} 条运行，执行错误 {data.errors} 条。</p>
      <label>查看明细　
        <select aria-label="评测筛选" value={view} onChange={e => setView(e.target.value)}>
          <option value="all">全部版本</option>
          <option value="issues">判定或定位未命中</option>
          {['3.0', '3.1'].map(v => <option key={v} value={v}>B001 v{v}</option>)}
        </select>　{visible.length} 条
      </label>
      <p className="caption">有视觉调用的审核单元定位命中 {data.inspected_localized} / {data.inspected_readable}。总览还计入预检跳过的材料。</p>
      {visible.length === 0 && <p>当前筛选没有记录。</p>}
      {visible.map(row => <article key={row.sample + row.version}>
        <strong>{row.sample} · v{row.version}</strong>
        <p>预期 {verdict(row.expected,row.expected_scope)}　实际 {verdict(row.actual,row.actual_scope)}</p>
        <small>{row.correct ? '判定一致' : '判定需检查'} · {explain(row.reason) || states[row.state]}</small>
        <p>定位 {row.localized} / {row.readable}　工具成功 {row.tools_ok} / {row.tools}</p>
        <p className="caption">{row.llm || '未调用调度模型'} · {row.vlm || '未调用视觉模型'}</p>
        <p className="caption">{seconds(row.duration_ms)} · {row.tokens ?? '—'} tokens</p>
      </article>)}
    </section>
  </Modal>
}
