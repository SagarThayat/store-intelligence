import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true, rewrite: p => p.replace(/^\/api/, '') },
      '/ws': { target: 'ws://localhost:8000', ws: true, changeOrigin: true, rewrite: p => p.replace(/^\/ws/, '') }
    }
  }
})
