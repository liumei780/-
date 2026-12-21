import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => {
  const env = { ...loadEnv(mode, process.cwd(), ''), ...process.env }
  const backend = env.VITE_PROXY_TARGET || `http://localhost:${env.SERVER_PORT || 8080}`
  return {
  plugins: [vue()],
  server: {
    port: Number(env.VITE_PORT || 5173),
    proxy: {
      '/api': {
        target: backend,
        changeOrigin: true
      }
    }
  },
  build: {
    outDir: 'dist',
    chunkSizeWarningLimit: 1500
  }
  }
})
