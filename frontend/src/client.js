export const versions = ['3.0', '3.1']
export const isTerminal = (state) => state === 'completed' || state === 'error'

export class ApiError extends Error {
  constructor(status, detail) {
    super(
      detail === 'local_ocr_required'
        ? '请启用本地 OCR 或显式配置允许图片外发的 VLM 后重试。'
        : detail === 'invalid_png'
          ? 'PNG 数据或尺寸无效，请替换图片。'
          : status === 401 || status === 403
            ? '访问令牌无效，请打开连接设置更新令牌。'
            : status >= 500
              ? `审核服务暂时不可用（${status} · ${detail}）。`
              : `请求失败（${status} · ${detail}）。`,
    )
    this.status = status
  }
}

export async function request(path, token, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: {
      Authorization: `Bearer ${token}`,
      ...options.headers,
    },
  }).catch((err) => {
    if (options.signal?.aborted) throw err
    throw Error('无法连接审核服务，请检查网络或本地服务后重试。')
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new ApiError(
      res.status,
      typeof body.detail === 'string' ? body.detail : res.statusText,
    )
  }
  return res
}

export async function getCases(token, page, signal) {
  return (
    await request(`/api/cases?page=${page}&size=10`, token, { signal })
  ).json()
}

export async function getCase(token, id, signal) {
  return (
    await request('/api/cases/' + encodeURIComponent(id), token, { signal })
  ).json()
}

export async function createCase(token, draft, files, parent, signal) {
  const body = new FormData()
  if (parent) body.append('parent',parent)
  body.append('case', JSON.stringify(draft))
  files.forEach((file) => body.append('files', file, file.name))
  return (
    await request('/api/cases', token, { method: 'POST', body, signal })
  ).json()
}

export async function launch(caseId, version, key, token, signal) {
  return (
    await request(`/api/cases/${encodeURIComponent(caseId)}/runs`, token, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
      body: JSON.stringify({ rule_id: 'B001', rule_version: version }),
      signal,
    })
  ).json()
}

export function runPath(id) {
  return '/api/runs/' + encodeURIComponent(id)
}

export function parseEvent(block) {
  let id, event
  const data = []
  for (const line of block.split(/\r?\n/)) {
    const colon = line.indexOf(':')
    if (colon < 0) continue
    const key = line.slice(0, colon),
      value = line.slice(colon + 1).replace(/^ /, '')
    if (key === 'id') id = Number(value)
    if (key === 'event') event = value
    if (key === 'data') data.push(value)
  }
  if (Number.isSafeInteger(id) && id > 0 && event && data.length) {
    return { id, event, data: JSON.parse(data.join('\n')) }
  }
}

export async function readStream(body, onEvent) {
  const reader = body.getReader(),
    decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let split
      while ((split = /\r?\n\r?\n/.exec(buffer))) {
        const event = parseEvent(buffer.slice(0, split.index))
        buffer = buffer.slice(split.index + split[0].length)
        if (event) onEvent(event)
      }
    }
  } finally {
    reader.releaseLock()
  }
}

function pause(ms, signal) {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted()
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', stop)
      resolve()
    }, ms)
    function stop() {
      clearTimeout(timer)
      reject(signal.reason)
    }
    signal.addEventListener('abort', stop, { once: true })
  })
}

export async function watchRun({
  archived = false,
  id,
  token,
  signal,
  onEvent,
  onState,
  onConnection,
}) {
  const base = runPath(id)
  let finalSnapshot
  let cursor = 0,
    retries = 0,
    sawTerminal = false
  while (true) {
    signal.throwIfAborted()
    try {
      // Completed snapshots are immutable. Fetch once, independently of SSE replay.
      if (archived && !finalSnapshot) {
        const saved = await (await request(base, token, { signal })).json()
        if (isTerminal(saved.state)) {
          finalSnapshot = saved
          onState(saved)
        }
      }
      const res = await request(base + '/events', token, {
        signal,
        headers: { 'Last-Event-ID': String(cursor) },
      })
      onConnection('connected')
      await readStream(res.body, (item) => {
        if (item.id <= cursor) return
        cursor = item.id
        sawTerminal ||= isTerminal(item.event)
        retries = 0
        onEvent(item)
      })
      const snapshot = finalSnapshot ?? await (await request(base, token, { signal })).json()
      if (!finalSnapshot) onState(snapshot)
      if (isTerminal(snapshot.state) && sawTerminal) {
        onConnection('complete')
        return
      }
    } catch (err) {
      if (signal.aborted || (err instanceof ApiError && err.status < 500))
        throw err
    }
    onConnection('retrying')
    await pause(Math.min(600 * 2 ** Math.min(retries++, 4), 8000), signal)
  }
}
