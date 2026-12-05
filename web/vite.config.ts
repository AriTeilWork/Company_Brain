import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')

  return {
    plugins: [react()],
    server: {
      // In development the API is reached through the same origin, like behind
      // the production gateway: /api/ goes to the local FastAPI backend.
      proxy: {
        '/api': {
          target: env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000',
          changeOrigin: true,
        },
      },
    },
    build: {
      // The production build always goes to web/dist; Nginx serves it from there (#112).
      outDir: 'dist',
      emptyOutDir: true,
    },
    test: {
      environment: 'jsdom',
    },
  }
})
