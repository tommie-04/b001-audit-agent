import React, { useRef, useState, useEffect } from 'react'
import { Plus, X, Upload, FileImage } from 'lucide-react'
import { roles } from './preview'
import { versions } from './client'
import { expandFile, Suggestions } from './Intake'

function Thumbnail({ file }) {
  const ref = useRef(null)
  useEffect(() => {
    const url = URL.createObjectURL(file)
    ref.current.src = url
    return () => URL.revokeObjectURL(url)
  }, [file])
  return <img ref={ref} alt={'预览 ' + file.name} />
}

export function Modal({ title, onClose, children }) {
  const ref = useRef(null)
  useEffect(() => {
    const el = ref.current
    el.showModal()
    return () => el.close()
  }, [])
  return (
    <dialog
      aria-label={title}
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div className="modal-inner">
        <div className="section-title">
          <h2>{title}</h2>
          <button
            type="button"
            className="icon-button"
            aria-label="关闭"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  )
}

const date = () => new Date().toLocaleDateString('sv-SE')
export function CaseForm({ token, canSuggest, shop, onClose, onCreate, busy, error }) {
  const [rows, setRows] = useState([
    { id: crypto.randomUUID(), role: 'package_photos', page: 1, file: null },
  ])
  const form = useRef(null)
  const [pending, setPending] = useState(false)
  const [revision, resetSuggestions] = useState(0)
  const files = rows.map(r => r.file).filter(Boolean)
  const [decoding, setDecoding] = useState(false)
  async function choose(input, row) {
    const files = Array.from(input.files)
    input.value = ''
    if (!files.length) return
    if (files.length + rows.length > 9) return setValidation('最多 8 页材料。')
    setDecoding(true)
    setValidation('')
    try {
      const next = []
      for (const file of files) {
        const pages = await expandFile(file, token)
        if (rows.length - 1 + next.length + pages.length > 8) throw Error('最多 8 页材料。')
        const source = crypto.randomUUID()
        pages.forEach((file, i) => next.push({
          id: !next.length ? row.id : crypto.randomUUID(), role: row.role, file,
          source, page: pages.length === 1 && !next.length && !row.file ? row.page : i + 1,
        }))
      }
      resetSuggestions(n => n + 1)
      setRows(rows.flatMap(r => r.id === row.id ? next : [r]))
    } catch (err) {
      setValidation(err.message)
    } finally {
      setDecoding(false)
    }
  }
  const [selected, setSelected] = useState(versions)
  const [validation, setValidation] = useState('')
  const patch = (id, data) =>
    setRows((rows) =>
      rows.map((row) => (row.id === id ? { ...row, ...data } : row)),
    )
  function submit(e) {
    e.preventDefault()
    if (pending || decoding || busy) return
    const f = new FormData(e.currentTarget)
    if (new Set(rows.map(r => (r.source || r.id) + ':' + Number(r.page))).size !== rows.length)
      return setValidation('同一文件的源页码不可重复。')
    if (
      !selected.length ||
      rows.some((row) => !row.file || row.file.size > 10 * 1024 * 1024)
    ) {
      setValidation(
        '请选择规则版本，并为每页上传不超过 10 MiB 的 PNG 或 JPEG。',
      )
      return
    }
    setValidation('')
    const declaration = {}
    for (const key of [
      'market',
      'category',
      'power_mode',
      'declared_model',
      'package_longest_edge_mm',
    ]) {
      declaration[key] = f.get(key)?.trim() || null
    }
    onCreate(
      {
        review_date: f.get('review_date'),
        declaration,
        materials: rows.map((row) => ({
          material_id: row.source || row.id,
          role: row.role,
          page_index: Number(row.page),
        })),
      },
      rows.map((row) => row.file),
      selected,
    )
  }
  return (
    <Modal title="新建审核案件" onClose={onClose}>
      <form ref={form} onSubmit={submit}>
        <fieldset disabled={busy}>
          <legend>商品申报{shop && ' · '+shop}</legend>
          <p className="caption">
            B001 适用于销往 Q 市场的可充电桌面灯。请按商品实际情况填写，信息不全时会转交人工复核。
          </p>
          <div className="form-grid">
            {[
              ['商品型号', 'declared_model', 'EDU-753'],
              ['销售市场', 'market', 'Q'],
              ['商品品类', 'category', '桌面灯'],
              ['供电方式', 'power_mode', '可充电'],
            ].map(([label, name, placeholder]) => (
              <label key={name}>
                {label}
                <input name={name} placeholder={'例如 '+placeholder} />
              </label>
            ))}
            <label>
              包装最长边（mm）
              <input
                name="package_longest_edge_mm"
                type="number"
                min="0.000001"
                step="any"
                placeholder="例如 90"
              />
            </label>
            <label>
              审核日期
              <input
                name="review_date"
                type="date"
                defaultValue={date()}
                required
              />
            </label>
          </div>
        </fieldset>
        <fieldset disabled={busy || decoding || pending}>
          <legend>材料页</legend>
          <p className="caption">
            PNG / JPEG / PDF · 单文件 10 MiB，最多 8 页。PDF 在本机逐页转换，请核对页码与类型。
          </p>
          {rows.map((row, i) => (
            <div className="upload-row" key={row.id}>
              <label>
                材料 {i + 1}
                <select
                  aria-label={'材料类型 ' + (i + 1)}
                  value={row.role}
                  onChange={(e) => setRows(rows.map(r =>
                    (r.id === row.id || (row.source && row.source === r.source))
                      ? { ...r, role: e.target.value } : r))}
                >
                  {Object.entries(roles).map(([k, v]) => (
                    <option value={k} key={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                源页码
                <input
                  aria-label={'源页码 ' + (i + 1)}
                  type="number"
                  min="1"
                  max="2147483647"
                  required
                  value={row.page}
                  onChange={(e) => patch(row.id, { page: e.target.value })}
                />
              </label>
              <label className="file-label">
                <span>
                  {row.file ? (
                    <Thumbnail file={row.file} />
                  ) : (
                    <FileImage size={15} />
                  )}
                  {row.file?.name || '选择图片或 PDF'}
                </span>
                <input
                  aria-label={'上传 PNG ' + (i + 1)}
                  type="file"
                  accept="image/png,image/jpeg,application/pdf"
                  multiple={!row.file}
                  onChange={(e) => choose(e.target, row)}
                />
              </label>
              {(rows.length > 1 || row.file) && (
                <button
                  type="button"
                  aria-label={'移除材料 ' + (i + 1)}
                  className="icon-button"
                  onClick={() =>
                    rows.length === 1
                      ? patch(row.id, { file: null })
                      : setRows(rows.filter((r) => r.id !== row.id))
                  }
                >
                  <X size={16} />
                </button>
              )}
            </div>
          ))}
          {canSuggest && files.length > 0 && <Suggestions
            key={revision + ':' + rows.map(r => r.id).join(',')}
            files={files} token={token} form={form} pending={pending} setPending={setPending}/>}
          {files.length > 0 && !rows.some(r => r.file && r.role === 'certificate_pages') &&
            <p className="caption">未添加证明文件，建议补充含覆盖型号和有效期的证明页。</p>}
          {files.length > 0 && !rows.some(r => r.file && r.role === 'package_photos') &&
            <p className="caption">建议补充包含型号、编号和标签连接处的包装全图。</p>}
          {rows.length < 8 && (
            <button
              type="button"
              className="text-button"
              onClick={() =>
                setRows([
                  ...rows,
                  {
                    id: crypto.randomUUID(),
                    role: 'certificate_pages',
                    page: 1,
                    file: null,
                  },
                ])
              }
            >
              <Plus size={15} />
              添加材料页
            </button>
          )}
        </fieldset>
        <fieldset disabled={busy}>
          <legend>审核规则版本</legend>
          <div className="checks">
            {versions.map((version) => (
              <label key={version}>
                <input
                  type="checkbox"
                  checked={selected.includes(version)}
                  onChange={() =>
                    setSelected(
                      selected.includes(version)
                        ? selected.filter((v) => v !== version)
                        : [...selected, version].sort(),
                    )
                  }
                />
                B001 v{version}
              </label>
            ))}
          </div>
        </fieldset>
        {(validation || error) && (
          <p role="alert" className="error">
            {validation || error}
          </p>
        )}
        <button className="button primary" disabled={busy || decoding || pending}>
          <Upload size={16} />
          {busy ? '提交中…' : decoding ? '解码中…' : '提交审核'}
        </button>
      </form>
    </Modal>
  )
}
