import { execFileSync } from 'node:child_process'
import { realpathSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const projectRoot = resolve(dirname(realpathSync(fileURLToPath(import.meta.url))), '../..')
const manifest = resolve(projectRoot, 'pyproject.toml')
const version = execFileSync('uv', ['version', '--short'], {cwd: projectRoot, encoding: 'utf8'}).trim()

export default defineConfig({
  define: {__ZEMS_VERSION__: JSON.stringify(version)},
  plugins: [
    react(),
    {
      name: 'zems-project-version',
      configureServer(server) {
        server.watcher.add(manifest)
        server.watcher.on('change', file => {
          if (file === manifest) void server.restart()
        })
      },
    },
  ],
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
