import { defineConfig } from 'vite'

const api = process.env.AUDIT_BACKEND_URL || 'http://127.0.0.1:8000'
const proxy = { '/api': api, '/health': api }
export default defineConfig({ server: { proxy }, preview: { proxy } })
