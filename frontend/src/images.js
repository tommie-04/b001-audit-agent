const limit = 10 * 1024 ** 2
export async function prepareImage(file) {
  if (file.size > limit) throw Error('单页不能超过 10 MiB。')
  const bytes = new Uint8Array(await file.slice(0, 8).arrayBuffer())
  const jpeg = bytes[0] === 255 && bytes[1] === 216 && bytes[2] === 255
  if (!jpeg && bytes.join() !== '137,80,78,71,13,10,26,10')
    throw Error('仅支持 PNG 或 JPEG 图片，请检查文件格式。')
  const bitmap = await createImageBitmap(file, {
    imageOrientation: 'from-image',
  }).catch(() => {
    throw Error('无法解码图片，请检查文件是否损坏。')
  })
  try {
    const { width, height } = bitmap
    if (Math.max(width, height) > 8192 || width * height > 16000000)
      throw Error('图片尺寸过大：最长边 8192 像素，最多 1600 万像素。')
    if (!jpeg) return file
    const canvas = Object.assign(document.createElement('canvas'), {
      width,
      height,
    })
    canvas.getContext('2d').drawImage(bitmap, 0, 0)
    const blob = await new Promise((resolve) =>
      canvas.toBlob(resolve, 'image/png'),
    )
    if (!blob || blob.size > limit)
      throw Error('JPEG 转 PNG 失败或转换后超过 10 MiB。')
    return new File([blob], file.name.replace(/\.jpe?g$/i, '') + '.png', {
      type: 'image/png',
    })
  } finally {
    bitmap.close()
  }
}
