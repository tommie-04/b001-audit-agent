import { test, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'
const recording = JSON.parse(
  readFileSync(new URL('../src/recording.json', import.meta.url), 'utf8'),
)
const png = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg==',
  'base64',
)
const nav = (page, label) =>
  page.getByRole('navigation').getByRole('button', { name: label })
const active = (page) => page.getByRole('button', { name: '运行 90 mm 示例' })
const shot = (page, info, name) =>
  page.screenshot({ path: info.outputPath(name + '.png'), fullPage: true })

test('opens both archived verdicts, switches evidence and replays events', async ({
  page,
}, info) => {
  await page.goto('/')
  await page.getByRole('button', { name: '管理员登录' }).click()
  await page.getByText('示例案件', { exact: true }).click()
  await expect(page.getByText('通过', { exact: true })).toBeVisible()
  await expect(page.getByText('驳回', { exact: true })).toBeVisible()
  await shot(page, info, 'workbench-overview')
  await page.getByRole('button', { name: '复核证据' }).last().click()
  await expect(page.getByRole('button', { name: 'v3.1' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await page.getByRole('button', { name: /证明文件.*第/ }).click()
  await expect(
    page.getByRole('img', { name: '示例证明文件示意图' }),
  ).toBeVisible()
  await nav(page, 'Agent 日志').click()
  await page.getByRole('button', { name: '回放事件' }).click()
  await expect(page.getByText('0 / 12 条事件')).toBeVisible()
  await expect(page.locator('.event')).toHaveCount(12, { timeout: 15000 })
  await page.getByText('工具返回', { exact: true }).first().click()
  await expect(page.locator('.event[open]')).toContainText('B001.2 · 标签位置与附签连接')
  await expect(page.locator('.timeline')).not.toContainText(/clause_refs|span_id|policy_sha256|[a-f0-9]{32}/)
})
test('mobile navigation, modal keyboard dismissal and content fit', async ({
  page,
}, info) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByRole('button', { name: '管理员登录' }).click()
  await page.getByText('示例案件', { exact: true }).click()
  await expect(active(page)).toBeVisible()
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(390)
  await shot(page, info, 'workbench-mobile')
  await nav(page, '材料与证据').click()
  await expect(page.getByRole('button', { name: 'v3.1' })).toBeVisible()
  await page.getByRole('button', { name: '商家登录' }).click()
  await page.getByRole('button', { name: '新建案件' }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(nav(page, 'Agent 日志')).toHaveCount(0)
})
test('submits multipart case, resumes authenticated events, fetches chosen original page and restores a run', async ({
  page,
}) => {
  let body,
    auth,
    imageHeaders,
    cursors = [],
    keys = []
  const run = recording.runs['3.0']
  await page.route('**/api/**', async (route) => {
    const u = new URL(route.request().url()),
      headers = route.request().headers()
    if (u.pathname === '/api/cases/uploaded')
      return route.fulfill({
        json: {
          case_id: 'uploaded',
          declaration: { declared_model: '测试型号' },
          materials: [],
          runs: [
            { rule_version: '3.0', run_id: run.run_id, state: 'completed' },
          ],
        },
      })
    if (u.pathname.endsWith('/cases') && route.request().method() === 'GET') return route.fulfill({ json: { items: [] } })
    if (u.pathname.endsWith('/cases')) {
      body = route.request().postDataBuffer().toString('latin1')
      auth = headers.authorization
      return route.fulfill({
        status: 201,
        json: { case_id: 'uploaded', material_sha256s: [] },
      })
    }
    if (u.pathname.endsWith('/runs')) {
      keys.push(headers['idempotency-key'])
      return route.fulfill({ status: 202, json: { run_id: run.run_id } })
    }
    if (u.pathname.endsWith('/events')) {
      cursors.push(headers['last-event-id'])
      const subset =
        cursors.length === 1
          ? [recording.events['3.0'][0]]
          : recording.events['3.0']
      return route.fulfill({
        contentType: 'text/event-stream',
        body: subset
          .map(
            (e) =>
              'id: ' +
              e.id +
              '\nevent: ' +
              e.event +
              '\ndata: ' +
              JSON.stringify(e.data) +
              '\n\n',
          )
          .join(''),
      })
    }
    if (u.pathname.includes('/materials/')) {
      imageHeaders = [headers.authorization, u.search]
      return route.fulfill({ contentType: 'image/png', body: png })
    }
    return route.fulfill({
      json: cursors.length === 1 ? { state: 'collecting' } : run,
    })
  })
  await page.goto('/')
  await page.getByRole('button', { name: '连接设置' }).first().click()
  await page.getByLabel('API 访问令牌').fill('chosen-test-token')
  await page.getByRole('button', { name: '保存连接' }).click()
  await page.getByRole('button', { name: '新建案件' }).click()
  await page.getByLabel('商品型号').fill('测试型号')
  await page.getByLabel('源页码 1').fill('2')
  await page
    .getByLabel('上传 PNG 1')
    .setInputFiles({ name: 'page.png', mimeType: 'image/png', buffer: png })
  await expect(page.getByAltText('预览 page.png')).toBeVisible()
  await page.getByLabel('B001 v3.1').uncheck()
  await page.getByRole('button', { name: '提交审核' }).click()
  await expect(page.getByText('通过', { exact: true })).toBeVisible()
  expect(auth).toBe('Bearer chosen-test-token')
  expect(body).toContain('"page_index":2')
  expect(body).toContain('filename="page.png"')
  expect(cursors).toEqual(['0', '1'])
  await expect(page.getByRole('button', { name: '复核证据' })).toHaveCount(0)
  await expect(nav(page, 'Agent 日志')).toHaveCount(0)
  await page.getByRole('button', { name: '管理员登录' }).click()
  await page.getByRole('button', { name: '复核证据' }).click()
  await expect(page.locator('.photo img')).toBeVisible()
  expect(imageHeaders).toEqual(['Bearer chosen-test-token', '?page_index=1'])
  await expect(page.getByLabel('证据区域')).toBeVisible()
  await page.getByLabel('区域标注').uncheck()
  await expect(page.getByLabel('证据区域')).toHaveCount(0)
  await page.reload()
  await expect(page.getByText('通过', { exact: true })).toBeVisible()
  expect(keys.length).toBe(1)
})
test('runs both rules against the real stack and reads protected evidence', async ({
  page,
}, info) => {
  test.skip(
    process.env.AUDIT_E2E !== '1',
    'Requires the local audit stack and configured 90 mm demo bundle.',
  )
  test.setTimeout(210000)
  await page.goto('/')
  if (process.env.AUDIT_API_TOKEN) {
    await page.getByRole('button', { name: '连接设置' }).first().click()
    await page.getByLabel('API 访问令牌').fill(process.env.AUDIT_API_TOKEN)
    await page.getByRole('button', { name: '保存连接' }).click()
  }
  await page.getByText('示例案件', { exact: true }).click()
  await active(page).click()
  await expect(active(page)).toHaveCount(0)
  await expect(page.getByText('通过', { exact: true })).toBeVisible({
    timeout: 185000,
  })
  await expect(page.getByText('驳回', { exact: true })).toBeVisible({
    timeout: 185000,
  })
  await shot(page, info, 'verified-comparison')
  await page.getByRole('button', { name: '管理员登录' }).click()
  await page.getByRole('button', { name: '复核证据' }).last().click()
  await expect(page.getByLabel('证据区域')).toBeVisible()
  await expect
    .poll(() => page.locator('.photo img').evaluate((el) => el.naturalWidth))
    .toBeGreaterThan(100)
  await shot(page, info, 'verified-evidence')
  await nav(page, 'Agent 日志').click()
  const count = await page.locator('.event').count()
  expect(count).toBeGreaterThan(5)
  await page.getByRole('button', { name: '回放事件' }).click()
  await expect(page.locator('.event')).toHaveCount(count, { timeout: 15000 })
  await shot(page, info, 'verified-events')
})

test('GitHub Pages production subpath previews without requesting an API or credentials', async ({
  page,
}, info) => {
  const backend = []
  await page.route('https://audit-qa.github.io/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/health' || path.startsWith('/api/')) {
      backend.push(path)
      return route.fulfill({ status: 404, body: '' })
    }
    const relative = path.slice('/b001-audit-agent/'.length) || 'index.html'
    if (!/^(index\.html|assets\/[\w.-]+)$/.test(relative))
      return route.fulfill({ status: 404, body: '' })
    const type = relative.endsWith('.html')
      ? 'text/html'
      : relative.endsWith('.css')
        ? 'text/css'
        : 'text/javascript'
    return route.fulfill({
      contentType: type,
      body: readFileSync(new URL('../dist/' + relative, import.meta.url)),
    })
  })
  await page.goto('https://audit-qa.github.io/b001-audit-agent/')
  await expect(page.getByText('静态演示', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: '提交商品，开始合规审核' })).toBeVisible()
  await expect(nav(page, '我的申报')).toBeVisible()
  await shot(page, info, 'merchant-portal')
  await page.getByRole('button', { name: '新建案件' }).click()
  await expect(page.getByRole('link', { name: '打开本地工作台' })).toHaveAttribute(
    'href', 'http://127.0.0.1:5173/',
  )
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '管理员登录' }).click()
  await expect(nav(page, '人工审核')).toBeVisible()
  await expect(nav(page, 'Agent 日志')).toBeVisible()
  await expect(page.getByRole('link', { name: '项目文档' })).toHaveAttribute(
    'href',
    /github\.com\/tommie-04/,
  )
  await page.getByRole('button', { name: '评测快照', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText('已测 20 / 20')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '在本机运行', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText(
    'npm --prefix frontend run dev',
  )
  await page.getByRole('button', { name: '关闭' }).click()
  await nav(page, '材料与证据').click()
  await expect(page.getByText('示意图', { exact: true })).toBeVisible()
  expect(backend).toEqual([])
})

test('evaluation snapshot shows denominators without launching a run', async ({ page }) => {
  const writes = []
  page.on('request', r => { if (r.method() === 'POST') writes.push(r.url()) })
  await page.setViewportSize({width:375, height:812})
  await page.goto('/')
  await page.getByRole('button', { name: '管理员登录' }).click()
  await page.getByRole('button', {name:'评测快照'}).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('已测 20 / 20')
  await expect(dialog.locator('article')).toHaveCount(20)
  await page.getByLabel('评测筛选').selectOption('3.1')
  await expect(dialog.locator('article')).toHaveCount(10)
  await expect(dialog).toContainText('标签载体不符合包装尺寸要求')
  await expect(dialog).not.toContainText('carrier_not_allowed')
  expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBeTruthy()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  expect(writes).toEqual([])
})

test('review queue separates ambiguous, rejected and execution error runs', async ({ page }) => {
  const sample = (label, reason) => ({ state: 'completed', result: { label, reason }, evidence: [], facts: [] })
  const results = {
    'needs-review': sample('ambiguous', '附签连接处不可读'),
    rejected: sample('reject', '附签载体不符合要求'),
    failed: { state: 'error', result: { error_code: 'vision_invalid_fields' } },
  }
  await page.route('**/api/cases?*', route => route.fulfill({ json: { items: [
    { case_id: 'a', declaration: { declared_model: 'DESK-01' }, runs: [
      { run_id: 'needs-review', rule_version: '3.0', state: 'completed' },
      { run_id: 'old', rule_version: '3.0', state: 'error' },
      { run_id: 'rejected', rule_version: '3.1', state: 'completed' },
    ] },
    { case_id: 'b', declaration: { declared_model: 'DESK-02' }, runs: [
      { run_id: 'failed', rule_version: '3.0', state: 'error' },
    ] },
  ] } }))
  await page.route('**/api/runs/*', route => route.fulfill({ json: results[route.request().url().split('/').at(-1)] }))
  await page.goto('/')
  await expect(nav(page, '我的申报')).toBeVisible()
  await expect(nav(page, 'Agent 日志')).toHaveCount(0)
  await page.getByRole('button', { name: '管理员登录' }).click()
  await expect(page.getByRole('button', { name: '新建案件' })).toHaveCount(0)
  await expect(page.locator('.review-queue .archive')).toContainText('附签连接处不可读')
  await page.getByRole('button', { name: '机器驳回', exact: true }).click()
  await expect(page.locator('.review-queue .archive')).toContainText('附签载体不符合要求')
  await page.getByRole('button', { name: '执行失败', exact: true }).click()
  await expect(page.locator('.review-queue .archive')).toContainText('DESK-02')
})

test('merchant guides and browser-local support handoff connect the two portals', async ({ page }) => {
  await page.route('**/health', route => route.fulfill({ json: { model_mode: 'live', vision_mode: 'live' } }))
  await page.route('**/api/cases?*', route => route.fulfill({ json: { items: [] } }))
  await page.goto('/')
  await expect(page.locator('.topbar').getByRole('button', { name: '商家登录' })).toBeVisible()
  await nav(page, '商品申报需求文档').click()
  await expect(page.getByText('80 mm', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'v3.0', exact: true }).click()
  await expect(page.getByText('100 mm', { exact: true })).toBeVisible()
  await nav(page, '技术支持').click()
  await expect(page.getByRole('heading', { name: '连接诊断' })).toBeVisible()
  await nav(page, '我的申报').click()
  await expect(page.getByText('暂无可查看的申报。')).toBeVisible()
  await nav(page, '咨询客服').click()
  await page.getByRole('button', {name:'人工客服'}).click()
  await page.getByLabel('问题描述').fill('证明补件后原申报还在吗？')
  await page.getByRole('button', { name: '提交工单' }).click()
  await expect(page.getByText('证明补件后原申报还在吗？', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '管理员登录' }).click()
  await nav(page, 'Agent 日志').click()
  await expect(page.getByRole('button', { name: '查看示例日志' })).toBeVisible()
  await nav(page, '商家问题').click()
  await page.getByLabel('回复', { exact: true }).fill('请保留原案件 ID，并在补件说明中填写。')
  await page.getByRole('button', { name: '保存回复' }).click()
  await page.reload()
  await nav(page, '商家问题').click()
  await expect(page.getByText('请保留原案件 ID，并在补件说明中填写。')).toBeVisible()
  await page.getByRole('button', { name: '商家登录' }).click()
  await nav(page, '咨询客服').click()
  await page.getByRole('button',{name:'聊天历史'}).click()
  await page.getByRole('button',{name:/证明补件后/}).click()
  await expect(page.getByText('请保留原案件 ID，并在补件说明中填写。')).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('merchant policy citations and follow-up', async ({ page }) => {
  await page.route('**/health', route => route.fulfill({json:{model_mode:'scripted'}}))
  const queries = []
  await page.route('**/api/support/ask', route => {
    queries.push(route.request().postDataJSON())
    return route.fulfill({json:{mode:'references',answer:'查看原文',sources:[
      {title:'Listing',section:'Title',context:'Product title example',url:'https://seller-us.tiktok.com/',retrieved:'2026-01-01'}
    ]}})
  })
  await page.goto('/')
  await nav(page, '咨询客服').click()
  await page.getByLabel('你的问题').fill('标题')
  await page.getByRole('button',{name:'查询依据'}).click()
  await page.getByText('Listing / Title',{exact:false}).click()
  await expect(page.getByText('Product title example')).toBeVisible()
  await page.getByLabel('你的问题').fill('长度呢')
  await page.getByRole('button',{name:'继续追问'}).click()
  await expect.poll(()=>queries.length).toBe(2)
  expect(queries[1].previous).toBe('标题')
})

test('chat binds version, opens inline sources and resets on scope change', async ({page}) => {
  await page.route('**/health',route=>route.fulfill({json:{model_mode:'scripted'}}))
  await page.route('**/api/support/ask',route=>{
    const {version} = route.request().postDataJSON()
    return route.fulfill({json:{mode:'references',answer:'见条款 [1]',sources:[
      {title:version,section:'B001.2',context:'包装尺寸要求'}
    ]}})
  })
  await page.goto('/')
  await nav(page,'咨询客服').click()
  await page.getByLabel('咨询范围').selectOption('3.1')
  await page.getByLabel('你的问题').fill('B001.2')
  await page.getByLabel('你的问题').press('Enter')
  await page.getByRole('button',{name:'[1]',exact:true}).click()
  await expect(page.getByText('包装尺寸要求')).toBeVisible()
  await expect(page.locator('.qa-source')).toContainText('3.1')
  await page.getByLabel('咨询范围').selectOption('3.0')
  await expect(page.locator('.qa-turn')).toHaveCount(0)
})

test('automatic search, saved sessions and simplified merchant home', async ({page}) => {
  await page.route('**/health',route=>route.fulfill({json:{model_mode:'scripted'}}))
  await page.route('**/api/support/ask',route=>{
    const {auto} = route.request().postDataJSON()
    return route.fulfill({json:{mode:'references',answer:auto?'自动回答':'手动',version:'3.1',sources:[]}})
  })
  await page.goto('/')
  await expect(page.locator('.portal-hero')).toBeVisible()
  await expect(page.locator('.portal-flow,.portal-links')).toHaveCount(0)
  await nav(page,'咨询客服').click()
  await expect(page.getByText('常见申报问题')).toHaveCount(0)
  await page.getByLabel('你的问题').fill('附签可以挂起来吗？')
  await page.getByLabel('你的问题').press('Enter')
  await expect(page.getByText('自动回答')).toBeVisible()
  await page.getByRole('button',{name:'新对话'}).click()
  await page.reload()
  await nav(page,'咨询客服').click()
  await page.getByRole('button',{name:'聊天历史'}).click()
  await page.getByRole('button',{name:/附签可以挂起来/}).click()
  await expect(page.getByText('自动回答')).toBeVisible()
})

test('local evaluation snapshots support diagnosis, OCR, RAG and export', async ({page})=>{
  await page.goto('/')
  await page.getByRole('button', { name:'管理员登录' }).click()
  await nav(page,'评测中心').click()
  const center=page.locator('.eval-center')
  await expect(center).toContainText('15/20')
  await expect(center).toContainText('72/72')
  await center.getByLabel('评测筛选').selectOption('issues')
  await expect(center.locator('article')).toHaveCount(5)
  await center.locator('summary').first().click()
  await expect(center.locator('details[open]')).toContainText('取证记录')
  await center.getByRole('button',{name:'OCR',exact:true}).click()
  await expect(center).toContainText('104 / 104')
  await center.getByRole('button',{name:'RAG',exact:true}).click()
  await expect(center).toContainText('Recall@4 90.0%')
  for (const format of ['JSON','Markdown']) {
    const pending=page.waitForEvent('download')
    await center.getByRole('button',{name:format}).click()
    const file=await pending
    const content=readFileSync(await file.path(),'utf8')
    if(format==='JSON') expect(JSON.parse(content).groups.live.results).toHaveLength(20)
    else expect(content).toContain('## RAG')
  }
})
