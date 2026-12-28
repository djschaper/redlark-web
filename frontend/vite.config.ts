/// <reference types="vitest/config" />
import vue from '@vitejs/plugin-vue'
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { defineConfig, type Plugin } from 'vite'

const here = (path: string) => fileURLToPath(new URL(path, import.meta.url))

/**
 * Writes sw.js (from pwa/sw.js) into the build with the list of files the installed app needs
 * offline, and a version that changes whenever any of them does, so phones pick up each new build.
 */
function serviceWorker(): Plugin {
  return {
    name: 'redlark-service-worker',
    apply: 'build',
    enforce: 'post',
    generateBundle(_options, bundle) {
      const template = readFileSync(here('./pwa/sw.js'), 'utf8')
      const hash = createHash('sha256').update(template)
      const built = Object.keys(bundle)
        .filter((name) => !name.endsWith('.map'))
        .sort()
      for (const name of built) {
        const item = bundle[name]
        hash.update(name).update(item.type === 'chunk' ? item.code : item.source)
      }
      const publicDir = here('./public')
      const copied = readdirSync(publicDir)
        .filter((name) => !name.startsWith('.'))
        .sort()
      for (const name of copied) hash.update(name).update(readFileSync(`${publicDir}/${name}`))
      const files = [...new Set(['index.html', ...built, ...copied])]
      const version = hash.digest('hex').slice(0, 12)
      const marker = 'const BUILD = __REDLARK_BUILD__'
      if (!template.includes(marker)) this.error(`pwa/sw.js must contain "${marker}"`)
      this.emitFile({
        type: 'asset',
        fileName: 'sw.js',
        source: template.replace(marker, `const BUILD = ${JSON.stringify({ version, files })}`),
      })
    },
  }
}

// Main single-page app. Built into the Python package so FastAPI serves it.
export default defineConfig({
  plugins: [vue(), serviceWorker()],
  build: {
    outDir: '../backend/redlark/static',
    emptyOutDir: true,
  },
  server: {
    // The What's new page reads CHANGELOG.md from the top of the repository.
    fs: { allow: ['..'] },
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
  test: {
    environment: 'node',
  },
})
