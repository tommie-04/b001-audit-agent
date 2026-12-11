import React, { useEffect, useRef } from 'react'

// Isometric dimension drawing used for the case header and clearly marked example illustrations.
export function Diagram({ size, certificate = false }) {
  const ref = useRef(null)
  useEffect(() => {
    const canvas = ref.current
    function draw() {
      const width = 420,
        height = 188
      const dpr = Math.min(window.devicePixelRatio || 1, 3)
      const scale = Math.max(1, canvas.clientWidth / width) * dpr
      canvas.width = width * scale
      canvas.height = height * scale
      const c = canvas.getContext('2d')
      c.scale(scale, scale)
      const mint = '#a9d0b6',
        ink = '#356353',
        light = '#bbdbbd'
      function path(points, fill = null, stroke = mint, lw = 1) {
        c.beginPath()
        c.moveTo(...points[0])
        points.slice(1).forEach((p) => c.lineTo(...p))
        if (fill) {
          c.closePath()
          c.fillStyle = fill
          c.fill()
        }
        if (stroke) {
          c.strokeStyle = stroke
          c.lineWidth = lw
          c.stroke()
        }
      }
      function label(s, x, y, color = mint, font = '10px monospace') {
        c.font = font
        c.fillStyle = color
        c.fillText(s, x, y)
      }
      for (let x = 8; x < width; x += 20)
        for (let y = 7; y < height; y += 20) {
          c.fillStyle = 'rgba(182,220,190,.22)'
          c.fillRect(x, y, 1, 1)
        }
      if (certificate) {
        path(
          [
            [130, 15],
            [289, 15],
            [289, 172],
            [130, 172],
          ],
          '#dae5d2',
        )
        label('CERTIFICATE', 150, 42, '#365d49', 'bold 15px monospace')
        for (const [i, str] of [
          'QLAB-753826',
          'EDU-753',
          '2029-01-01',
          '2029-07-12',
        ].entries()) {
          path(
            [
              [150, 56 + i * 25],
              [262, 56 + i * 25],
            ],
            null,
            '#91ab91',
          )
          label(str, 150, 71 + i * 25, '#365d49')
        }
        return
      }
      path(
        [
          [86, 68],
          [197, 24],
          [303, 65],
          [191, 112],
        ],
        '#59806b',
        light,
        1.3,
      )
      path(
        [
          [86, 68],
          [191, 112],
          [191, 171],
          [86, 125],
        ],
        '#315b4e',
        light,
        1.3,
      )
      path(
        [
          [191, 112],
          [303, 65],
          [303, 124],
          [191, 171],
        ],
        '#416e57',
        light,
        1.3,
      )
      path(
        [
          [131, 49],
          [147, 43],
          [253, 86],
          [237, 93],
        ],
        '#8daa86',
        light,
      )
      path(
        [
          [237, 93],
          [253, 86],
          [253, 104],
          [237, 112],
        ],
        '#739778',
        light,
      )
      for (let i = 0; i < 10; i++)
        path(
          [
            [99 + i * 2.3, 90 + i * 0.92],
            [99 + i * 2.3, 99 + i * 0.92],
          ],
          null,
          '#a7c8a4',
          i % 3 === 0 ? 1.9 : 0.7,
        )
      c.beginPath()
      c.moveTo(277, 102)
      c.bezierCurveTo(300, 138, 340, 69, 352, 88)
      c.strokeStyle = mint
      c.stroke()
      path(
        [
          [345, 84],
          [378, 76],
          [399, 91],
          [349, 108],
          [339, 94],
        ],
        '#c7d99b',
        '#d5e4b0',
      )
      c.beginPath()
      c.arc(346, 94, 1.9, 0, 7)
      c.fillStyle = ink
      c.fill()
      path(
        [
          [354, 94],
          [379, 85],
        ],
        null,
        ink,
      )
      path(
        [
          [358, 98],
          [379, 90],
        ],
        null,
        ink,
      )
      const p = [78, 51],
        q = [185, 9]
      path([p, q], null, '#ddedaa')
      path(
        [
          [76, 47],
          [80, 55],
        ],
        null,
        '#ddedaa',
      )
      path(
        [
          [183, 5],
          [187, 13],
        ],
        null,
        '#ddedaa',
      )
      c.save()
      c.translate(98, 36)
      c.rotate(-0.36)
      label(size ? size + ' mm' : 'L', 0, 0, '#ddebaf', 'bold 12px monospace')
      c.restore()
      path(
        [
          [87, 134],
          [87, 148],
          [162, 180],
        ],
        null,
        '#6f9982',
      )
      label('FIG. 01', 274, 165, '#9cbba4', '9px monospace')
    }
    draw()
    const obs = new ResizeObserver(draw)
    obs.observe(canvas)
    return () => obs.disconnect()
  }, [size, certificate])
  return (
    <canvas
      ref={ref}
      className="diagram"
      role="img"
      aria-label={
        certificate ? '示例证明文件示意图' : '带有附签的包装尺寸示意图'
      }
    />
  )
}
