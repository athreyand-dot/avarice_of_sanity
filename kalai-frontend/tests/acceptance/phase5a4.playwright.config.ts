import { defineConfig } from '@playwright/test'
import path from 'node:path'

const acceptanceRoot = process.env.PHASE5A4_ACCEPTANCE_ROOT
if (!acceptanceRoot || !process.env.PHASE5A4_FRONTEND_URL) {
  throw new Error('Run this configuration with the isolated Phase 5A4 acceptance runner.')
}

export default defineConfig({
  testDir: '.',
  testMatch: 'phase5a4-clarification.spec.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 10_000 },
  outputDir: path.join(acceptanceRoot, 'playwright-artifacts'),
  reporter: [
    ['list'],
    ['json', { outputFile: process.env.PHASE5A4_REPORT_PATH || path.join(acceptanceRoot, 'playwright-report.json') }],
  ],
  use: {
    baseURL: process.env.PHASE5A4_FRONTEND_URL,
    headless: true,
    actionTimeout: 10_000,
    screenshot: 'off',
    trace: 'off',
  },
})
