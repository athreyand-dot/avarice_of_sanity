import { defineConfig } from '@playwright/test'
import path from 'node:path'

const acceptanceRoot = process.env.PHASE5A6_ACCEPTANCE_ROOT
if (!acceptanceRoot || !process.env.PHASE5A6_FRONTEND_URL) {
  throw new Error('Run this configuration with the isolated Phase 5A6 acceptance runner.')
}

export default defineConfig({
  testDir: '.',
  testMatch: process.env.KALAI_PHASE71_ONLY === '1'
    ? ['phase71-discovery.spec.ts']
    : process.env.KALAI_PHASE8_ONLY === '1'
      ? ['phase8-lifecycle.spec.ts']
    : ['KALAI_PHASE63_ONLY', 'KALAI_PHASE65_ONLY', 'KALAI_PHASE66_ONLY', 'KALAI_PHASE67_ONLY'].some((flag) => process.env[flag] === '1')
    ? ['phase63-ingestion.spec.ts']
    : process.env.KALAI_PHASE62_ONLY === '1'
      ? ['phase62-integrations.spec.ts']
      : ['phase5a6-handoffs.spec.ts', 'phase5a7-context.spec.ts'],
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 10_000 },
  outputDir: path.join(acceptanceRoot, 'playwright-artifacts'),
  reporter: [
    ['list'],
    ['json', { outputFile: process.env.PHASE5A6_REPORT_PATH || path.join(acceptanceRoot, 'playwright-report.json') }],
  ],
  use: {
    baseURL: process.env.PHASE5A6_FRONTEND_URL,
    headless: true,
    actionTimeout: 10_000,
    screenshot: 'off',
    trace: 'off',
  },
})
