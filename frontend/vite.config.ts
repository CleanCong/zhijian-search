import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => ({
  plugins: [react()],

  // 生产构建挂在 FastAPI 的 /app 下，资源必须用 /app/assets/ 引用。
  // 不配 base 的话产物会引用根路径 /assets/，部署到子路径后全部 404。
  // 开发模式保持 /，否则本地要访问 localhost:5173/app/ 才能打开。
  base: mode === 'production' ? '/app/' : '/',
  server: {
    port: 5173,
    proxy: {
      // 开发期把 /api 转到后端，避免跨域
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    // 产物给 FastAPI 挂载，不需要 hash 前缀
    outDir: 'dist',
    sourcemap: false,
  },
}))
