import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const target = process.env.VITE_API || 'http://localhost:8095'
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5175, proxy: { '/admin/api': target, '/v1': target, '/health': target } },
})
