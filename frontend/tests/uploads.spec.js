import { test, expect } from '@playwright/test'

async function images(page) {
  const urls = await page.evaluate(() => {
    const c = document.createElement('canvas')
    c.width = 900
    c.height = 500
    const ctx = c.getContext('2d')
    ctx.fillStyle = 'white'
    ctx.fillRect(0, 0, 900, 500)
    ctx.fillStyle = 'black'
    ctx.font = '36px sans-serif'
    ctx.fillText('型号: TEST-901', 90, 120)
    ctx.fillText('编号: Q-123456', 90, 200)
    const png = c.toDataURL()
    ctx.fillText('有效期: 2024-01-01 至 2032-01-01', 90, 300)
    return [png, c.toDataURL('image/jpeg')]
  })
  return urls.map((url, i) => ({
    name: i ? 'certificate.jpg' : 'box.png',
    mimeType: i ? 'image/jpeg' : 'image/png',
    buffer: Buffer.from(url.split(',')[1], 'base64'),
  }))
}

test('mobile validates and replaces multiple pages, retries only failed launch', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const launches = []
  let created = 0
  await page.route('**/api/**', (route) => {
    const req = route.request()
    if (req.url().endsWith('/cases')) {
      created++
      return route.fulfill({ json: { case_id: 'partial' } })
    }
    if (req.url().endsWith('/runs')) {
      const v = req.postDataJSON().rule_version
      launches.push([v, req.headers()['idempotency-key']])
      if (v === '3.1' && launches.length < 3) return route.abort()
      return route.fulfill({ json: { run_id: v } })
    }
    if (req.url().endsWith('/events'))
      return route.fulfill({
        contentType: 'text/event-stream',
        body: 'id: 1\nevent: completed\ndata: {}\n\n',
      })
    return route.fulfill({
      json: {
        state: 'completed',
        result: { label: 'pass', reason: '预检', clause_ids: [] },
      },
    })
  })
  await page.goto('/')
  await page.getByText('新建案件').click()
  const upload = page.getByLabel('上传 PNG 1')
  const [png, jpg] = await images(page)
  await upload.setInputFiles({ ...png, buffer: Buffer.from('not png') })
  await expect(page.getByRole('alert')).toContainText('格式')
  await upload.setInputFiles(Array(9).fill(png))
  await expect(page.getByRole('alert')).toContainText('最多')
  await upload.setInputFiles([png, jpg])
  await expect(page.getByAltText('预览 certificate.png')).toBeVisible()
  await page.getByLabel('移除材料 2').click()
  await upload.setInputFiles(jpg)
  await expect(page.getByAltText('预览 box.png')).toHaveCount(0)
  await page.getByText('提交审核').dblclick()
  await expect(page.getByText('启动失败')).toBeVisible()
  await page.getByText('重试', { exact: true }).click()
  await expect(page.getByText('通过', { exact: true })).toHaveCount(2)
  expect(created).toBe(1)
  expect(launches).toHaveLength(3)
  expect(launches.filter(([v]) => v === '3.1')).toEqual([
    launches[2],
    launches[2],
  ])
})

test('real OCR upload and read-only recovery in a fresh browser', async ({
  page,
  browser,
  baseURL,
}) => {
  test.skip(process.env.AUDIT_E2E !== '1', 'requires local OCR stack')
  test.setTimeout(180000)
  await page.goto('/')
  await page.getByText('新建案件').click()
  const model = `P1-${Date.now()}`
  for (const [name, value] of Object.entries({
    declared_model: model,
    market: 'Q',
    category: '桌面灯',
    power_mode: '可充电',
    package_longest_edge_mm: '90',
    review_date: '2029-07-12',
  }))
    await page.locator(`[name=${name}]`).fill(value)
  await page.getByLabel('上传 PNG 1').setInputFiles(await images(page))
  await page.getByLabel('材料类型 2').selectOption('certificate_pages')
  const created = page.waitForResponse((r) => r.url().endsWith('/api/cases'))
  await page.getByText('提交审核').click()
  const { case_id } = await (await created).json()
  await expect(page.locator('.verdict .badge').filter({ hasText: /通过|驳回|待复核/ }))
    .toHaveCount(2, { timeout: 120000 })
  await page.getByRole('button', { name: '管理员登录' }).click()
  await page.getByText('复核证据').first().click()
  await expect(page.locator('.photo img')).toBeVisible()
  const next = await browser.newPage({ baseURL })
  const writes = []
  next.on('request', (r) => {
    if (r.method() === 'POST') writes.push(r.url())
  })
  await next.goto('/')
  await next.getByText('连接设置', { exact: true }).first().click()
  await next
    .getByLabel('API 访问令牌')
    .fill(process.env.AUDIT_API_TOKEN || 'audit-demo-local')
  await next.getByText('保存连接').click()
  await next.getByRole('button', { name: '管理员登录' }).click()
  await next.getByText('历史案件').click()
  await next.getByRole('dialog', { name: '历史案件' }).locator('.archive').filter({ hasText: model }).click()
  await expect(next.locator('.hero h2')).toContainText(model)
  await expect(next.locator('main')).not.toContainText(case_id)
  await expect(
    next.locator('.verdict button:enabled:not(.trace-link)'),
  ).toHaveCount(2)
  await next.getByText('历史案件').click()
  await next.getByRole('dialog', { name: '历史案件' }).locator('.archive').filter({ hasText: model }).click()
  await expect(
    next.locator('.verdict button:enabled:not(.trace-link)'),
  ).toHaveCount(2)
  await next.reload()
  await expect(
    next.locator('.verdict button:enabled:not(.trace-link)'),
  ).toHaveCount(2)
  await next.getByText('复核证据').last().click()
  await expect(next.locator('.photo img')).toBeVisible()
  await next.getByRole('navigation').getByText('Agent 日志').click()
  await expect(next.locator('.event').first()).toBeVisible()
  await expect(next.locator('.trace-metrics')).toContainText('OCR')
  await next.getByLabel('阶段', { exact: true }).selectOption('vision')
  await expect(next.locator('.event')).toHaveCount(2)
  await next.locator('.event summary').first().click()
  await next.getByText('查看证据 1').first().click()
  await expect(next.locator('.photo img')).toBeVisible()
  expect(writes).toEqual([])
  await next.close()
})

test('real single-version preflight saves source without inventing evidence', async ({
  page,
}) => {
  test.skip(process.env.AUDIT_E2E !== '1', 'requires local OCR stack')
  await page.goto('/')
  await page.getByText('新建案件').click()
  await page.getByLabel('销售市场').fill('EU')
  await page.getByLabel('上传 PNG 1').setInputFiles((await images(page))[0])
  await page.getByLabel('B001 v3.0').uncheck()
  await page.getByText('提交审核').click()
  await expect(page.getByText('规则不适用', { exact: true })).toBeVisible({
    timeout: 15000,
  })
  await expect(page.locator('.verdict')).toHaveCount(1)
  await page.getByRole('button', { name: '管理员登录' }).click()
  await page.getByRole('navigation').getByText('材料与证据').click()
  await expect(page.getByText('仅原图', { exact: true })).toBeVisible()
  await expect(page.locator('.photo img')).toBeVisible()
  await expect(page.getByLabel('证据区域')).toHaveCount(0)
  await page.getByRole('navigation').getByText('Agent 日志').click()
  await expect(
    page.locator('.event').getByText('适用性预检', { exact: true }),
  ).toBeVisible()
  await expect(page.locator('.trace-metrics')).toContainText('模型请求0')
  const exported = page.waitForEvent('download')
  await page.getByText('导出 JSON').click()
  const trace = JSON.parse(
    await (await exported).createReadStream().then(async (stream) => {
      let content = ''
      for await (const chunk of stream) content += chunk
      return content
    }),
  )
  expect(trace.summary.tool_calls).toBe(0)
  expect(trace.prediction.applicability).toBe('not_applicable')
})

test('PDF preview, cropped suggestions and explicit confirmation preserve original pages', async ({ page }) => {
  await page.route('**/health', route => route.fulfill({ json: { model_mode:'live', vision_mode:'ocr' } }))
  await page.goto('/')
  const [png] = await images(page)
  const encoded = png.buffer.toString('base64')
  let calls = 0
  await page.route('**/api/intake/pdf', route => route.fulfill({ json: { pages: [encoded, encoded] } }))
  await page.route('**/api/intake/suggest', route => {
    calls++
    expect(route.request().postDataBuffer().includes(Buffer.from('region.png'))).toBeTruthy()
    return route.fulfill({ json: { category: '桌面灯', declared_model: 'TEST-901' } })
  })
  await page.getByText('新建案件').click()
  await page.locator('[name=category]').fill('手填品类')
  await page.getByLabel('上传 PNG 1').setInputFiles({
    name:'sample.pdf', mimeType:'application/pdf', buffer:Buffer.from('%PDF-test')
  })
  await expect(page.getByLabel('源页码 2')).toHaveValue('2')
  await page.getByText('从材料提取申报建议').click()
  const image = page.getByAltText('待识别材料')
  await image.evaluate(el => el.decode())
  await image.scrollIntoViewIfNeeded()
  const area = await image.boundingBox()
  await page.mouse.move(area.x+5,area.y+5)
  await page.mouse.down()
  await page.mouse.move(area.x+140,area.y+80)
  await page.mouse.up()
  expect(calls).toBe(0)
  await page.getByRole('button', {name:'识别选区'}).click()
  await expect(page.getByText('确认填入空白项')).toBeVisible()
  await expect(page.locator('[name=declared_model]')).toHaveValue('')
  await page.getByText('确认填入空白项').click()
  await expect(page.locator('[name=category]')).toHaveValue('手填品类')
  await expect(page.locator('[name=declared_model]')).toHaveValue('TEST-901')
  await page.getByLabel('移除材料 2').click()
  await expect(page.getByText('确认填入空白项')).toHaveCount(0)
  expect(calls).toBe(1)
})
