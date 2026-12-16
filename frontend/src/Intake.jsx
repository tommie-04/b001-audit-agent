import React, { useEffect, useRef, useState } from 'react'
import { request } from './client'
import { prepareImage } from './images'

async function intake(action, file, token) {
  const body = new FormData()
  body.append('file', file)
  const response = await request('/api/intake/' + action, token, { method: 'POST', body })
  return response.json()
}

export async function expandFile(file, token) {
  if (await file.slice(0, 5).text() !== '%PDF-') return [await prepareImage(file)]
  if (file.size > 10 * 1024 ** 2) throw Error('PDF 不能超过 10 MiB。')
  const { pages } = await intake('pdf', file, token).catch(error => {
    if (error.status === 422) throw Error('请上传清晰、未加密且不超过 8 页的 PDF。')
    throw error
  })
  return pages.map((encoded, i) => {
    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0))
    return new File([bytes], file.name + ' · ' + (i + 1) + '.png', { type: 'image/png' })
  })
}

const labels = { declared_model: '商品型号', category: '商品品类', power_mode: '供电方式', market: '销售市场' }
function point(e) {
  const b = e.currentTarget.getBoundingClientRect()
  const clamp = x => Math.min(1, Math.max(0, x))
  return [clamp((e.clientX-b.left)/b.width), clamp((e.clientY-b.top)/b.height)]
}

async function crop(image, box) {
  const w = image.naturalWidth, h = image.naturalHeight
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(w * box.width)
  canvas.height = Math.round(h * box.height)
  if (Math.min(canvas.width, canvas.height) < 12) throw Error('请扩大框选区域。')
  canvas.getContext('2d').drawImage(image, -Math.round(w*box.left), -Math.round(h*box.top))
  const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'))
  if (!blob || blob.size > 10*1024**2) throw Error('请重新框选较小区域。')
  return new File([blob], 'region.png', { type: 'image/png' })
}

export function Suggestions({ files, token, form, pending, setPending }) {
  const [index, select] = useState(0)
  const [box, setBox] = useState(null)
  const [result, setResult] = useState(null)
  const [message, report] = useState('')
  const start = useRef(null), img = useRef(null)
  const file = files[index]
  useEffect(() => {
    const url = URL.createObjectURL(file)
    img.current.src = url
    return () => URL.revokeObjectURL(url)
  }, [file])
  function reset() { setResult(null); report(''); setBox(null); start.current = null }
  function move(e) {
    if (!start.current || pending) return
    const [x,y] = start.current, [u,v] = point(e)
    setBox({ left: Math.min(x,u), top: Math.min(y,v), width: Math.abs(x-u), height: Math.abs(y-v) })
  }
  async function read() {
    setPending(true); setResult(null); report('')
    try {
      const values = await intake('suggest', box ? await crop(img.current, box) : file, token)
      setResult(values)
      if (!Object.keys(values).length) report('未读到明确字段，请换页、框选或手动填写。')
    } catch (e) { report(e.message) } finally { setPending(false) }
  }
  function apply() {
    let count = 0
    for (const key of Object.keys(labels)) {
      const input = form.current.elements.namedItem(key)
      if (result[key] && !input.value.trim()) { input.value = result[key]; count++ }
    }
    report('已填入 ' + count + ' 项，保留原有申报。请核实后提交。')
    setResult(null)
    form.current.querySelector('input').focus()
  }
  return <details className="intake">
    <summary>从材料提取申报建议</summary>
    <p className="caption">可拖动框选局部。使用本地 PaddleOCR 识别选区或整页。建议仅用于填表，正式审核使用原页。</p>
    <select aria-label="建议来源" value={index} onChange={e => { reset(); select(Number(e.target.value)) }}>
      {files.map((f,i) => <option key={i} value={i}>{i+1} · {f.name}</option>)}
    </select>
    <div className="crop-area" onPointerDown={e => {
      if (pending) return
      reset(); start.current = point(e); e.currentTarget.setPointerCapture(e.pointerId)
    }} onPointerMove={move} onPointerUp={() => { start.current = null }} onPointerCancel={reset}>
      <img ref={img} alt="待识别材料" draggable={false}/>
      {box && <span style={Object.fromEntries(Object.entries(box).map(([k,v]) => [k,v*100+'%']))}/>}
    </div>
    <button type="button" className="button" onClick={read}>{pending ? '识别中…' : box ? '识别选区' : '识别整页'}</button>
    {box && <button type="button" className="text-button" onClick={reset}>清除选区</button>}
    {result && Object.keys(result).length > 0 && <>
      {Object.keys(labels).filter(k => result[k]).map(k => <p key={k}>{labels[k]} · {result[k]}</p>)}
      <button type="button" className="button" onClick={apply}>确认填入空白项</button>
    </>}
    <p role="status">{message}</p>
  </details>
}
