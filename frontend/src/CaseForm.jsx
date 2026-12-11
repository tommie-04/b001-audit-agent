import React, { useRef, useState, useEffect } from 'react'
import { Plus, X, Upload, FileImage } from 'lucide-react'
import { roles } from './preview'
import { versions } from './client'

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
export function CaseForm({ onClose, onCreate, busy, error }) {
  const [rows, setRows] = useState([
    { id: crypto.randomUUID(), role: 'package_photos', page: 1, file: null },
  ])
  const [selected, setSelected] = useState(versions)
  const [validation, setValidation] = useState('')
  const patch = (id, data) =>
    setRows((rows) =>
      rows.map((row) => (row.id === id ? { ...row, ...data } : row)),
    )
  function submit(e) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    if (
      !selected.length ||
      rows.some((row) => !row.file || row.file.size > 10 * 1024 * 1024)
    ) {
      setValidation('请选择规则版本，并为每页材料上传一张不超过 10 MB 的 PNG。')
      return
    }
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
          material_id: row.id,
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
      <form onSubmit={submit}>
        <fieldset disabled={busy}>
          <legend>商品申报</legend>
          <div className="form-grid">
            {[
              ['商品型号', 'declared_model', 'EDU-753'],
              ['销售市场', 'market', 'Q'],
              ['商品品类', 'category', '桌面灯'],
              ['供电方式', 'power_mode', '可充电'],
            ].map(([label, name, placeholder]) => (
              <label key={name}>
                {label}
                <input name={name} placeholder={placeholder} />
              </label>
            ))}
            <label>
              包装最长边（mm）
              <input
                name="package_longest_edge_mm"
                type="number"
                min="0.000001"
                step="any"
                placeholder="90"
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
        <fieldset disabled={busy}>
          <legend>材料页</legend>
          {rows.map((row, i) => (
            <div className="upload-row" key={row.id}>
              <label>
                材料 {i + 1}
                <select
                  aria-label={'材料类型 ' + (i + 1)}
                  value={row.role}
                  onChange={(e) => patch(row.id, { role: e.target.value })}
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
                  required
                  value={row.page}
                  onChange={(e) => patch(row.id, { page: e.target.value })}
                />
              </label>
              <label className="file-label">
                <span>
                  <FileImage size={15} />
                  {row.file?.name || '选择 PNG'}
                </span>
                <input
                  aria-label={'上传 PNG ' + (i + 1)}
                  type="file"
                  accept="image/png"
                  required
                  onChange={(e) => patch(row.id, { file: e.target.files[0] })}
                />
              </label>
              {rows.length > 1 && (
                <button
                  type="button"
                  aria-label={'移除材料 ' + (i + 1)}
                  className="icon-button"
                  onClick={() => setRows(rows.filter((r) => r.id !== row.id))}
                >
                  <X size={16} />
                </button>
              )}
            </div>
          ))}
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
          <legend>运行规则版本</legend>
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
            {error || validation}
          </p>
        )}
        <button className="button primary" disabled={busy}>
          <Upload size={16} />
          {busy ? '提交中…' : '提交审核'}
        </button>
      </form>
    </Modal>
  )
}
