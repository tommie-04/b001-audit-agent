import recording from './recording.json'
export const example = {
  review_date: '2029-07-12',
  declaration: {
    market: 'Q',
    category: '桌面灯',
    power_mode: '可充电',
    declared_model: 'EDU-753',
    package_longest_edge_mm: 90,
  },
  materials: [
    {
      material_id: 'm6f83f5ef9962ad129b652d20409e8bd2',
      role: 'package_photos',
      page_index: 1,
    },
    {
      material_id: 'mea46a9b7bc28c8286695db47316bd69a',
      role: 'certificate_pages',
      page_index: 1,
    },
  ],
}
export const roles = {
  package_photos: '包装照片',
  tag_photos: '附签照片',
  certificate_pages: '证明文件',
}
export const preview = { ...example, ...recording, preview: true }
