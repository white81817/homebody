import { defineConfig } from 'vite'
import { resolve } from 'path'

export default defineConfig({
  build: {
    lib: {
      entry: resolve(__dirname, 'src/scene.ts'),
      name: 'HomebodyScene',
      fileName: 'scene',
      formats: ['iife'],
    },
    outDir: 'dist',
    rollupOptions: {
      // Bundle Three.js into the IIFE so the script is self-contained
      external: [],
    },
  },
})
