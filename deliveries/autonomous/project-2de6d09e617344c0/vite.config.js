import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: { host: '0.0.0.0', port: 4206, strictPort: true, proxy: { '/api': { target: 'http://localhost:8206', changeOrigin: true } } },
  preview: { host: '0.0.0.0', port: 4206, strictPort: true },
})
