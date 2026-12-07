import { spawn, spawnSync } from 'node:child_process'
import { createServer } from 'node:net'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import crypto from 'node:crypto'
import { fileURLToPath } from 'node:url'

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const workspaceRoot = path.resolve(frontendRoot, '..')
const backendRoot = path.join(workspaceRoot, 'backend')
const pythonExecutable = path.join(backendRoot, '.venv', 'Scripts', 'python.exe')
const supportScript = path.join(backendRoot, 'scripts', 'phase55_browser_server.py')
const viteCli = path.join(frontendRoot, 'node_modules', 'vite', 'bin', 'vite.js')
const playwrightCli = path.join(frontendRoot, 'node_modules', '@playwright', 'test', 'cli.js')
const playwrightConfig = path.join(frontendRoot, 'tests', 'acceptance', 'phase5a6.playwright.config.ts')
const phase62 = process.argv.includes('--phase62')
const phase63 = process.argv.includes('--phase63')
const phase65 = process.argv.includes('--phase65')
const phase66 = process.argv.includes('--phase66')
const phase67 = process.argv.includes('--phase67')
const phase71 = process.argv.includes('--phase71')
const phase8 = process.argv.includes('--phase8')
const viteConfigArgs = process.env.KALAI_ACCEPTANCE_NATIVE_VITE_CONFIG === '1' ? ['--configLoader', 'native'] : []

function runChecked(executable, args, options, label) {
  const result = spawnSync(executable, args, { ...options, encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 })
  if (result.stdout) process.stdout.write(result.stdout)
  if (result.stderr) process.stderr.write(result.stderr)
  if (result.error) throw new Error(`${label} could not start: ${result.error.message}`)
  if (result.status !== 0) throw new Error(`${label} exited with status ${result.status}`)
}

async function unusedPort(used) {
  for (let attempt = 0; attempt < 12; attempt += 1) {
    const port = await new Promise((resolve, reject) => {
      const server = createServer()
      server.once('error', reject)
      server.listen(0, '127.0.0.1', () => {
        const address = server.address()
        if (!address || typeof address === 'string') return reject(new Error('No address'))
        server.close((error) => error ? reject(error) : resolve(address.port))
      })
    })
    if (port !== 8000 && port !== 5173 && !used.has(port)) {
      used.add(port)
      return port
    }
  }
  throw new Error('Unable to allocate acceptance ports')
}

async function waitForReady(child, url) {
  const deadline = Date.now() + 30_000
  let last = ''
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`Acceptance process exited early: ${child.exitCode}`)
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(1500) })
      if (response.ok) return
      last = `HTTP ${response.status}`
    } catch (error) {
      last = error instanceof Error ? error.message : String(error)
    }
    await new Promise((resolve) => setTimeout(resolve, 250))
  }
  throw new Error(`Acceptance process was not ready at ${url}: ${last}`)
}

async function main() {
  const cleanupRoot = await mkdtemp(path.join(os.tmpdir(), 'kalai-phase5a6-playwright-'))
  const databasePath = path.join(cleanupRoot, 'kalai-disposable-acceptance.db')
  const used = new Set()
  const apiPort = await unusedPort(used)
  const frontendPort = await unusedPort(used)
  const apiUrl = `http://127.0.0.1:${apiPort}`
  const frontendUrl = `http://127.0.0.1:${frontendPort}`
  const environment = {
    ...process.env,
    PYTHON_DOTENV_DISABLED: '1',
    ENVIRONMENT: 'test',
    DATABASE_URL: `sqlite:///${databasePath.replaceAll('\\', '/')}`,
    KALAI_ALLOW_DISPOSABLE_MIGRATION: '1',
    KALAI_DISPOSABLE_DATABASE_PATH: databasePath,
    PHASE55_EXPECTED_DB_PATH: databasePath,
    PHASE55_ACCEPTANCE_ROOT: cleanupRoot,
    PHASE5A6_ACCEPTANCE_ROOT: cleanupRoot,
    PHASE5A6_FRONTEND_URL: frontendUrl,
    PHASE5A6_API_URL: apiUrl,
    PHASE5A6_REPORT_PATH: path.join(cleanupRoot, 'playwright-report.json'),
    KALAI_PHASE62_ONLY: phase62 ? '1' : '0',
    KALAI_PHASE63_ONLY: phase63 ? '1' : '0',
    KALAI_PHASE65_ONLY: phase65 ? '1' : '0',
    KALAI_PHASE66_ONLY: phase66 ? '1' : '0',
    KALAI_PHASE67_ONLY: phase67 ? '1' : '0',
    KALAI_PHASE71_ONLY: phase71 ? '1' : '0',
    KALAI_PHASE8_ONLY: phase8 ? '1' : '0',
    SECRET_KEY: crypto.randomBytes(48).toString('base64url'),
    GROQ_API_KEY: '',
    OPENAI_API_KEY: '',
    ANTHROPIC_API_KEY: '',
    GOOGLE_API_KEY: '',
    AZURE_OPENAI_API_KEY: '',
    HF_TOKEN: '',
    STORAGE_PATH: path.join(cleanupRoot, 'storage'),
    EMBEDDING_CACHE_DIR: path.join(cleanupRoot, 'embedding-cache'),
    KALAI_VITE_CACHE_DIR: path.join(cleanupRoot, 'vite-cache'),
    CORS_ORIGINS: frontendUrl,
    VITE_API_BASE: apiUrl,
  }
  const options = { cwd: backendRoot, env: environment }
  const children = []
  try {
    runChecked(pythonExecutable, [supportScript, '--check-db'], options, 'Database isolation preflight')
    runChecked(pythonExecutable, ['-m', 'alembic', 'upgrade', 'head'], options, 'Fresh isolated migration')
    runChecked(pythonExecutable, [supportScript, '--bootstrap'], options, 'Synthetic acceptance bootstrap')
    for (const [executable, args, cwd, label] of [
      [pythonExecutable, [supportScript, '--serve', '--host', '127.0.0.1', '--port', String(apiPort)], backendRoot, 'API'],
      [process.execPath, [viteCli, '--host', '127.0.0.1', '--port', String(frontendPort), '--strictPort', ...viteConfigArgs], frontendRoot, 'Frontend'],
    ]) {
      const child = spawn(executable, args, { cwd, env: environment, windowsHide: true })
      children.push(child)
      await waitForReady(child, label === 'API' ? `${apiUrl}/__acceptance__/ready` : frontendUrl)
    }
    const playwright = spawn(process.execPath, [playwrightCli, 'test', '--config', playwrightConfig], {
      cwd: frontendRoot,
      env: environment,
      windowsHide: true,
      stdio: 'inherit',
    })
    children.push(playwright)
    const code = await new Promise((resolve) => playwright.once('exit', resolve))
    if (code !== 0) throw new Error(`Phase 5A6 Playwright exited with status ${code}`)
  } catch (error) {
    if (phase62 || phase63 || phase65 || phase66 || phase67) {
      const phase = phase67 ? '67' : phase66 ? '66' : phase65 ? '65' : phase63 ? '63' : '62'
      const failureRoot = await mkdtemp(path.join(os.tmpdir(), `kalai-phase${phase}-browser-failure-`))
      let stats = {}
      try {
        const report = JSON.parse(await readFile(environment.PHASE5A6_REPORT_PATH, 'utf8'))
        const { expected, unexpected, flaky, skipped } = report.stats
        stats = { expected, unexpected, flaky, skipped }
      } catch {
        // Startup failures may happen before Playwright creates a report.
      }
      await writeFile(path.join(failureRoot, 'summary.json'), JSON.stringify({
        suite: `Phase 6.${phase.at(-1)} external integration`,
        status: 'failed', stats,
      }, null, 2))
      process.stderr.write(`Redacted failure summary saved to ${failureRoot}\n`)
    }
    throw error
  } finally {
    for (const child of children) {
      if (child.exitCode === null) {
        child.kill()
        await Promise.race([
          new Promise((resolve) => child.once('exit', resolve)),
          new Promise((resolve) => setTimeout(resolve, 2000)),
        ])
      }
    }
    await rm(cleanupRoot, { recursive: true, force: true })
  }
}

main().catch((error) => {
  console.error(error)
  process.exit(1)
})
