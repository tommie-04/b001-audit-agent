import React from 'react'
import { Modal } from './CaseForm'
import data from './b001-eval.json'

const names = { pass: '通过', reject: '拒绝', ambiguous: '待复核', applicable: '适用', not_applicable: '不适用', unknown: '未知' }
const verdict = (label, scope) => [names[label] || '无结论', names[scope] || '未知'].join(' · ')
const seconds = n => n == null ? '—' : (n/1000).toFixed(2) + ' s'

export function Evaluation({ onClose }) {
  return <Modal title="B001 评测快照" onClose={onClose}>
    <section className="evaluation">
      <p>公开开发集 · 已测 {data.units} / {data.public_units} 个审核单元</p>
      <p className="caption">同一场景的两个版本分别使用官方材料。以下指标只描述本次样本。</p>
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
      {data.results.map(row => <article key={row.sample + row.version}>
        <strong>{row.sample} · v{row.version}</strong>
        <p>预期 {verdict(row.expected,row.expected_scope)}　实际 {verdict(row.actual,row.actual_scope)}</p>
        <small>{row.correct ? '一致' : '需检查'} · {row.reason || row.state}</small>
        <p className="caption">{row.llm} → {row.vlm} → Python 规则</p>
      </article>)}
    </section>
  </Modal>
}
