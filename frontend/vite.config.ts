/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'node:path'

const backend = process.env.HOMEBODY_BACKEND ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  server: {
    port: 5173,
    fs: {
      allow: [__dirname, path.resolve(__dirname, '../backend/fixtures/sample_2r2l.png')],
    },
    // Dev: the SPA runs on Vite, /api is proxied to uvicorn (backend/README).
    proxy: {
      '/billing/return': { target: backend, changeOrigin: true },
      '/api': { target: backend, changeOrigin: true },
    },
  },
  build: {
    chunkSizeWarningLimit: 900,
    rollupOptions: {
      output: {
        // three.js + r3f only load with the 3D route (React.lazy); keep them in their own chunk.
        manualChunks(id) {
          if (
            /node_modules\/(three|@react-three|three-stdlib|troika|camera-controls|maath|meshline)/.test(id)
          ) {
            return 'three'
          }
          if (/node_modules\/(react|react-dom|react-router|react-router-dom|scheduler)\//.test(id))
            return 'react'
          return undefined
        },
      },
    },
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.{ts,tsx}'],
  },
})
