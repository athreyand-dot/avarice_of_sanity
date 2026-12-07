import { defineConfig } from '@playwright/test'
import path from 'node:path'

const acceptanceRoot = process.env.PHASE55_ACCEPTANCE_ROOT
if (!acceptanceRoot || !process.env.PHASE55_FRONTEND_URL) {
  throw new Error('Run this configuration with the isolated Phase 5.6 acceptance runner.')
}

export default defineConfig({
  testDir: '.',
  testMatch: 'phase56-expansion.spec.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 160_000,
  expect: { timeout: 10_000 },
  outputDir: path.join(acceptanceRoot, 'playwright-artifacts'),
  reporter: [['list'], ['json', { outputFile: process.env.PHASE55_REPORT_PATH || path.join(acceptanceRoot, 'playwright-report.json') }]],
  use: {
    baseURL: process.env.PHASE55_FRONTEND_URL,
    headless: true,
    actionTimeout: 10_000,
    screenshot: 'off',
    trace: 'off',
  },
})
