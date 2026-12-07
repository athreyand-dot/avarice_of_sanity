import { spawn, spawnSync } from 'node:child_process'
import { createServer } from 'node:net'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import crypto from 'node:crypto'
import { fileURLToPath } from 'node:url'

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const workspaceRoot = path.resolve(frontendRoot, '..')
const backendRoot = path.join(workspaceRoot, 'backend')
const pythonExecutable = path.join(backendRoot, '.venv', 'Scripts', 'python.exe')
const supportScript = path.join(backendRoot, 'scripts', 'phase55_browser_server.py')
const playwrightConfig = path.join(frontendRoot, 'tests', 'acceptance', 'phase57.playwright.config.ts')
const viteCli = path.join(frontendRoot, 'node_modules', 'vite', 'bin', 'vite.js')
const playwrightCli = path.join(frontendRoot, 'node_modules', '@playwright', 'test', 'cli.js')
const children = []
let cleanupRoot

function assertInTempRoot(target) {
  const resolvedRoot = path.resolve(target)
  const resolvedTemp = path.resolve(os.tmpdir())
  if (!resolvedRoot.startsWith(`${resolvedTemp}${path.sep}`)) {
    throw new Error(`Refusing to remove a path outside the temporary directory: ${resolvedRoot}`)
  }
}

async function unusedPort(used) {
  for (let attempt = 0; attempt < 8; attempt += 1) {
    const port = await new Promise((resolve, reject) => {
      const server = createServer()
      server.once('error', reject)
      server.listen(0, '127.0.0.1', () => {
        const address = server.address()
        if (!address) return reject(new Error('No address'))
        server.close(() => resolve(address.port))
      })
    })
    if (!used.has(port) && port !== 8000 && port !== 5173) {
      used.add(port)
      return port
    }
  }
  throw new Error('Unable to allocate acceptance ports')
}

function runChecked(executable, args, options, label) {
  const result = spawnSync(executable, args, { ...options, encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 })
  if (result.stdout) process.stdout.write(result.stdout)
  if (result.stderr) process.stderr.write(result.stderr)
  if (result.error) throw new Error(`${label} could not start: ${result.error.message}`)
  if (result.status !== 0) throw new Error(`${label} exited with status ${result.status}`)
}

function startProcess(executable, args, options) {
  const child = spawn(executable, args, { ...options, windowsHide: true })
  let output = ''
  child.stdout?.on('data', (chunk) => { output = `${output}${chunk}`.slice(-20000) })
  child.stderr?.on('data', (chunk) => { output = `${output}${chunk}`.slice(-20000) })
  const handle = { child, label: options.label, getOutput: () => output }
  children.push(handle)
  return handle
}

async function waitForReady(handle, url) {
  const deadline = Date.now() + 30000
  while (Date.now() < deadline) {
    if (handle.child.exitCode !== null) throw new Error(`${handle.label} exited early`)
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(1500) })
      if (response.ok) return
    } catch {}
    await new Promise((resolve) => setTimeout(resolve, 250))
  }
  throw new Error(`${handle.label} was not ready at ${url}`)
}

async function main() {
  cleanupRoot = await mkdtemp(path.join(os.tmpdir(), 'kalai-phase57-playwright-'))
  assertInTempRoot(cleanupRoot)
  const databasePath = path.join(cleanupRoot, 'kalai-disposable-acceptance.db')
  const used = new Set()
  const apiPort = await unusedPort(used)
  const frontendPort = await unusedPort(used)
  const apiUrl = `http://127.0.0.1:${apiPort}`
  const frontendUrl = `http://127.0.0.1:${frontendPort}`
  const auditToken = crypto.randomBytes(32).toString('hex')
  const reportPath = path.join(cleanupRoot, 'playwright-report.json')
  const resultPath = path.join(cleanupRoot, 'browser-result.json')
  const environment = {
    ...process.env,
    PYTHON_DOTENV_DISABLED: '1',
    ENVIRONMENT: 'test',
    DATABASE_URL: `sqlite:///${databasePath.replaceAll('\\', '/')}`,
    KALAI_ALLOW_DISPOSABLE_MIGRATION: '1',
    KALAI_DISPOSABLE_DATABASE_PATH: databasePath,
    PHASE55_EXPECTED_DB_PATH: databasePath,
    PHASE55_ACCEPTANCE_ROOT: cleanupRoot,
    PHASE55_AUDIT_TOKEN: auditToken,
    PHASE55_FRONTEND_URL: frontendUrl,
    PHASE55_API_URL: apiUrl,
    PHASE55_REPORT_PATH: reportPath,
    PHASE55_RESULT_FILE: resultPath,
    SECRET_KEY: crypto.randomBytes(48).toString('base64url'),
    GROQ_API_KEY: '',
    OPENAI_API_KEY: '',
    ANTHROPIC_API_KEY: '',
    GOOGLE_API_KEY: '',
    STORAGE_PATH: path.join(cleanupRoot, 'storage'),
    EMBEDDING_CACHE_DIR: path.join(cleanupRoot, 'embedding-cache'),
    KALAI_VITE_CACHE_DIR: path.join(cleanupRoot, 'vite-cache'),
    CORS_ORIGINS: frontendUrl,
    VITE_API_BASE: apiUrl,
  }
  try {
    runChecked(pythonExecutable, [supportScript, '--check-db'], { cwd: backendRoot, env: environment }, 'Database isolation preflight')
    runChecked(pythonExecutable, ['-m', 'alembic', 'upgrade', 'head'], { cwd: backendRoot, env: environment }, 'Fresh isolated migration')
    runChecked(pythonExecutable, [supportScript, '--bootstrap'], { cwd: backendRoot, env: environment }, 'Synthetic cross-industry bootstrap')
    const backend = startProcess(pythonExecutable, [supportScript, '--serve', '--host', '127.0.0.1', '--port', String(apiPort)], { cwd: backendRoot, env: environment, label: 'Dedicated Phase 5.7 API' })
    const frontend = startProcess(process.execPath, [viteCli, '--host', '127.0.0.1', '--port', String(frontendPort), '--strictPort'], { cwd: frontendRoot, env: environment, label: 'Dedicated Phase 5.7 frontend' })
    await waitForReady(backend, `${apiUrl}/__acceptance__/ready`)
    await waitForReady(frontend, frontendUrl)
    const playwright = startProcess(process.execPath, [playwrightCli, 'test', '--config', playwrightConfig], { cwd: frontendRoot, env: environment, label: 'Phase 5.7 Playwright' })
    const exit = await new Promise((resolve, reject) => {
      playwright.child.once('error', reject)
      playwright.child.once('exit', (code, signal) => resolve({ code, signal }))
    })
    if (exit.code !== 0) {
      const report = await readFile(reportPath, 'utf8').catch(() => 'No Playwright report')
      throw new Error(`Phase 5.7 Playwright failed (${exit.code ?? exit.signal}).\n${report}\n${playwright.getOutput()}`)
    }
    const result = JSON.parse(await readFile(resultPath, 'utf8'))
    console.log(JSON.stringify({ phase: 'browser acceptance', status: result.status, playwrightTests: 5, result }, null, 2))
  } finally {
    for (const handle of [...children].reverse()) {
      if (handle.child.exitCode === null) {
        const exited = new Promise((resolve) => handle.child.once('exit', resolve))
        handle.child.kill()
        await Promise.race([exited, new Promise((resolve) => setTimeout(resolve, 4000))])
      }
    }
    try {
      assertInTempRoot(cleanupRoot)
      await rm(cleanupRoot, { recursive: true, force: true, maxRetries: 3, retryDelay: 500 })
    } catch (error) {
      console.error(JSON.stringify({ cleanupWarning: error.message }))
    }
  }
}

main().catch((error) => {
  console.error(error instanceof Error ? error.stack || error.message : String(error))
  process.exitCode = 1
})
