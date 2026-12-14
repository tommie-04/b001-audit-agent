// Compare page-local observations, ignoring transient evidence IDs and model-generated subject names.
function groups(run) {
  const pages = new Map(run.evidence.map(e => [e.evidence_id, [e.material_id, e.page_index]]))
  const subjects = new Map()
  for (const fact of run.facts) {
    const sources = fact.evidence_ids?.map(id => pages.get(id))
    if (!sources?.length || sources.some(s => !s)) return null
    const subject = JSON.stringify([sources.map(s => JSON.stringify(s)).sort(), fact.subject_id])
    if (!subjects.has(subject)) subjects.set(subject, [])
    subjects.get(subject).push(JSON.stringify([fact.kind, fact.state, fact.value]))
  }
  return JSON.stringify([...subjects].map(([id, facts]) =>
    JSON.stringify([JSON.parse(id)[0], facts.sort()])).sort())
}

export function comparisonNote(runs) {
  const a = runs['3.0'], b = runs['3.1']
  if (![a,b].every(r => r?.state === 'completed' && r.result)) return ''
  const changed = a.result.label !== b.result.label || a.result.applicability !== b.result.applicability
  const verdict = changed ? '两版判定不同。' : '两版判定一致。'
  if (![a,b].every(r => r.facts?.length && r.evidence?.length))
    return verdict + '取证记录不足，先核对规则适用范围。'
  const left = groups(a), right = groups(b)
  if (!left || !right) return verdict + '部分事实缺少来源，请复核原页。'
  if (left !== right) return verdict + '两版的取证字段或主体分组有差异，请先对照原图。'
  return verdict + '两版逐页字段值、状态和主体分组一致。' +
    (changed ? '请对照决定性条款和版本门槛。' : '')
}
