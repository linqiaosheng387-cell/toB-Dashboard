import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 8685,
    // 本地开发时把相对路径 /api 请求转发到本机后端，生产环境由 Nginx 处理同源转发。
    proxy: {
      '/api': { target: 'http://127.0.0.1:6563', changeOrigin: true },
    },
  },
})
