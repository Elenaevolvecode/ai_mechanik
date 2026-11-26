import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// В режиме разработки запросы /api проксируются на бэкенд (порт 8000)
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    proxy: { '/api': process.env.VITE_API_URL || 'http://127.0.0.1:8000' },
  },
})
