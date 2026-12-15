// Public TikTok Shop US Academy articles. Keep source snapshots out of git.
const { chromium } = require('../frontend/node_modules/playwright')
const fs = require('node:fs')
const ids = ['1418345612003114','1707918207813422','3196690250417921','3238037484275457','2297870046414638','5203348292765486']
async function main() {
  const browser = await chromium.launch(process.env.CHROME_CHANNEL ? {channel:process.env.CHROME_CHANNEL} : {})
  try {

    const dir = 'local-data/support/articles'
    fs.mkdirSync(dir,{recursive:true})
    for (const id of ids) {
      const page = await browser.newPage()
      try {
        const url = 'https://seller-us.tiktok.com/university/essay?knowledge_id=' + id
        await page.goto(url,{waitUntil:'domcontentloaded',timeout:40000})
        const article = page.locator('article .converted-html, article .editor-container').first()
        await article.waitFor({timeout:18000})
        const data = await article.evaluate(el => {
          const blocks = []
          const walk = node => {
            if (node.nodeType === 3) {
              const text = node.textContent.trim()
              if (text) blocks.push(['text',text])
              return
            }
            if (node.nodeType !== 1 || ['SCRIPT','STYLE','SVG'].includes(node.tagName)) return
            const text = node.textContent?.trim()
            if (!text) return
            if (node.tagName === 'TR') {
              const header = node.closest('table').rows[0].textContent.trim()
              blocks.push(['row',header === text ? text : header+' | '+text])
            } else if (/^H[1-6]$/.test(node.tagName)) blocks.push(['heading',text])
            else if (node.querySelector('div,p,li,tr,h1,h2,h3,h4,h5,h6,section,ul,ol,table')) {
              node.childNodes.forEach(walk)
            } else blocks.push(['text',text])
          }
          walk(el)
          return {title:document.title,blocks}
        })
        console.log(id,data.title,data.blocks.length,data.blocks.filter(b=>b[0]==='heading').length)
        if (data.blocks.map(b=>b[1]).join('').length < 500) throw Error('Incomplete article '+id)
        fs.writeFileSync(dir+'/'+id+'.json',JSON.stringify({...data,id,url,retrieved:new Date().toISOString()}))
      } catch(e) {console.warn(id,e.message.slice(0,120));process.exitCode=1}
      finally {await page.close()}
    }
  } finally { await browser.close() }
}
main().catch(e=>{console.error(e.message);process.exitCode=1})
