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
  await nav(page, '运行记录').click()
  await page.getByRole('button', { name: '回放事件' }).click()
  await expect(page.getByText('0 / 12 条事件')).toBeVisible()
  await expect(page.locator('.event')).toHaveCount(12)
  await page.getByText('工具返回', { exact: true }).first().click()
  await expect(page.locator('.event[open] pre')).toContainText('clause_refs')
})
test('mobile navigation, modal keyboard dismissal and content fit', async ({
  page,
}, info) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByText('示例案件', { exact: true }).click()
  await expect(active(page)).toBeVisible()
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(390)
  await shot(page, info, 'workbench-mobile')
  await page.getByRole('button', { name: '新建案件' }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await nav(page, '材料与证据').click()
  await expect(page.getByRole('button', { name: 'v3.1' })).toBeVisible()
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
  await page.getByRole('button', { name: '复核证据' }).last().click()
  await expect(page.getByLabel('证据区域')).toBeVisible()
  await expect
    .poll(() => page.locator('.photo img').evaluate((el) => el.naturalWidth))
    .toBeGreaterThan(100)
  await shot(page, info, 'verified-evidence')
  await nav(page, '运行记录').click()
  const count = await page.locator('.event').count()
  expect(count).toBeGreaterThan(5)
  await page.getByRole('button', { name: '回放事件' }).click()
  await expect(page.locator('.event')).toHaveCount(count, { timeout: 15000 })
  await shot(page, info, 'verified-events')
})

test('GitHub Pages production subpath previews without requesting an API or credentials', async ({
  page,
}) => {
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
  await page.getByRole('button', {name:'评测快照'}).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('已测 20 / 20')
  await expect(dialog.locator('article')).toHaveCount(20)
  await page.getByLabel('评测筛选').selectOption('3.1')
  await expect(dialog.locator('article')).toHaveCount(10)
  await expect(dialog).toContainText('carrier_not_allowed')
  expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBeTruthy()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  expect(writes).toEqual([])
})

test('recent cases show latest attempt per version', async ({page}) => {
  await page.route('**/health', route => route.fulfill({json:{model_mode:'live',vision_mode:'live'}}))
  await page.route('**/api/cases?*', route => route.fulfill({json:{items:[{
    case_id:'recent-b001', declaration:{declared_model:'DESK-01'}, runs:[
      {rule_version:'3.0',state:'completed'}, {rule_version:'3.0',state:'error'}
    ]
  }]}}))
  await page.goto('/')
  await expect(page.locator('.recent-cases button')).toContainText('DESK-01')
  await expect(page.locator('.recent-cases button')).not.toContainText('执行失败')
})
