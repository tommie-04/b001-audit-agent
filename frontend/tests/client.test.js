import test from 'node:test'
import assert from 'node:assert/strict'
import { parseEvent, readStream, watchRun } from '../src/client.js'

const block = (i, name, data) =>
  `id: ${i}\r\nevent: ${name}\r\ndata: ${JSON.stringify(data)}\r\n\r\n`
test('reads UTF-8 and CRLF across every byte boundary', async () => {
  const bytes = new TextEncoder().encode(
    block(1, 'queued', { reason: '证据' }) +
      ': keepalive\r\n\r\n' +
      block(2, 'completed', {}),
  )
  const stream = new ReadableStream({
    start(c) {
      for (const b of bytes) c.enqueue(Uint8Array.of(b))
      c.close()
    },
  })
  const result = []
  await readStream(stream, (item) => result.push(item))
  assert.deepEqual(
    result.map((i) => i.id),
    [1, 2],
  )
  assert.equal(result[0].data.reason, '证据')
  assert.equal(parseEvent(': heartbeat'), undefined)
})
test('resumes at last event, drops redelivery and retrieves terminal status', async (t) => {
  const cursors = [],
    seen = [],
    updates = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(options.headers.Authorization, 'Bearer session')
    if (url.endsWith('/events')) {
      cursors.push(options.headers['Last-Event-ID'])
      return new Response(
        block(1, 'queued', {}) +
          (cursors.length === 2 ? block(2, 'completed', {}) : ''),
      )
    }
    return Response.json({
      state: cursors.length === 2 ? 'completed' : 'collecting',
    })
  })
  await watchRun({
    id: 'run',
    token: 'session',
    signal: new AbortController().signal,
    onEvent: (i) => seen.push(i.id),
    onState: (i) => updates.push(i.state),
    onConnection: () => {},
  })
  assert.deepEqual(cursors, ['0', '1'])
  assert.deepEqual(seen, [1, 2])
  assert.deepEqual(updates, ['collecting', 'completed'])
})

import { comparisonNote } from '../src/compare.js'
test('version comparison distinguishes extraction drift and rule changes', () => {
  function run(id, label) {
    return { state:'completed', result:{label}, evidence:[{evidence_id:id,material_id:'m',page_index:1}],
      facts:['carrier','label_model'].map(kind => ({
        kind, state:'known', value:kind, evidence_ids:[id], subject_id:id,
      })) }
  }
  const a = run('x','pass'), b = run('y','reject')
  const note = () => comparisonNote({'3.0':a,'3.1':b})
  assert.match(note(), /版本门槛/)
  b.facts[0].subject_id = 'z'
  assert.match(note(), /对照原图/)
  b.facts[0].evidence_ids = ['unknown']
  assert.match(note(), /缺少来源/)
  b.state = 'collecting'
  assert.equal(note(), '')
})

import {explain,caseLabel,runLabel,clause} from '../src/display.js'
test('business copy distinguishes missing evidence from unreadable fields and hides internal IDs',()=>{
  assert.equal(explain('无法确认必要字段 label_model。'),'无法确认标签上的商品型号。')
  assert.equal(explain('清晰完整的检查范围内缺少字段 certificate_number。'),'提交的材料中缺少证明文件上的材料编号。')
  assert.equal(clause('B001.2'),'B001.2 · 标签位置与附签连接')
  assert.equal(caseLabel({case_id:'internal',shop_name:'青禾家居',declaration:{category:'桌面灯',declared_model:'EDU-753'}}),'青禾家居 · 桌面灯 · EDU-753')
  assert.equal(runLabel({run_id:'internal',rule_version:'3.1',decision:'pass',label:'reject'}),'B001 3.1 · 人工复核 · 通过')
})
