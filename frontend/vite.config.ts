import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 后端地址。默认本机，可以用环境变量指向别的机器：
//   VITE_API_TARGET=http://192.168.1.20:8000 npm run dev
//
// 为什么需要这个：如果 B 和 C 不在同一台机器，B 的 127.0.0.1 是 B 自己，
// 连不到 C 的服务。前端代码里都是相对路径（/api、/media），
// 靠这里的 proxy 转发，所以只改一处就够。
const target = process.env.VITE_API_TARGET || 'http://127.0.0.1:8000'

export default defineConfig(({ mode }) => ({
  plugins: [react()],

  // 生产构建挂在 FastAPI 的 /app 下，资源必须用 /app/assets/ 引用。
  // 不配 base 的话产物会引用根路径 /assets/，部署到子路径后全部 404。
  // 开发模式保持 /，否则本地要访问 localhost:5173/app/ 才能打开。
  base: mode === 'production' ? '/app/' : '/',
  server: {
    port: 5173,
    proxy: {
      // API
      '/api': {
        target,
        changeOrigin: true,
      },
      // 音频。**不能漏** —— 后端返回的 audio_url 是 /media/audio/xxx.mp3，
      // 不代理的话浏览器会向 dev server 要这个文件，直接 404。
      // 表现是「音频加载失败」，但其实是路径没转发过去。
      '/media': {
        target,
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
