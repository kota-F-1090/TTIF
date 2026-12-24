import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 開発中は Vite(5173) が画面を、FastAPI(8000) が API を担当する。
// /api へのリクエストは proxy で FastAPI に転送されるので、画面側は常に "/api/..." と書けばよい。
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
