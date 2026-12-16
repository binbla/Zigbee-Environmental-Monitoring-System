import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': { target: 'http://127.0.0.1:8765', ws: true } },
  },
  build: {
    license: { fileName: 'THIRD-PARTY.md' },
    rollupOptions: {
      output: {
        onlyExplicitManualChunks: true,
        manualChunks(id) {
          if (id.includes('/node_modules/zrender/')) return 'chart-renderer'
          if (id.includes('/node_modules/echarts/')) return 'charts'
          if (id.includes('/node_modules/three/build/three.core.js')) return 'spatial-core'
          if (id.includes('/node_modules/three/build/three.module.js')) return 'spatial-webgl'
        },
      },
    },
  },
})
