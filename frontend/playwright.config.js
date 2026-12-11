import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  outputDir: './test-results',
  timeout: 35000,
  use: { channel: 'msedge', viewport: { width: 1366, height: 768 } },
})
