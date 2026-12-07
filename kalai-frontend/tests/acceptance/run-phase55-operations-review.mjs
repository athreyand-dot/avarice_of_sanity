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
const playwrightConfig = path.join(frontendRoot, 'tests', 'acceptance', 'phase55.playwright.config.ts')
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

function runChecked(executable, args, options, label) {
  const result = spawnSync(executable, args, {
    ...options,
    encoding: 'utf8',
    maxBuffer: 8 * 1024 * 1024,
  })
  if (result.stdout) process.stdout.write(result.stdout)
  if (result.stderr) process.stderr.write(result.stderr)
  if (result.error) throw new Error(`${label} could not start: ${result.error.message}`)
  if (result.status !== 0) throw new Error(`${label} exited with status ${result.status}`)
}

async function unusedLoopbackPort(used) {
  for (let attempt = 0; attempt < 8; attempt += 1) {
    const port = await new Promise((resolve, reject) => {
      const server = createServer()
      server.once('error', reject)
      server.listen(0, '127.0.0.1', () => {
        const address = server.address()
        if (!address || typeof address === 'string') {
          server.close(() => reject(new Error('Could not reserve a local TCP port')))
          return
        }
        server.close((error) => error ? reject(error) : resolve(address.port))
      })
    })
    if (port !== 8000 && port !== 5173 && !used.has(port)) {
      used.add(port)
      return port
    }
  }
  throw new Error('Unable to allocate distinct local acceptance ports')
}

function startProcess(executable, args, { cwd, env, label }) {
  const child = spawn(executable, args, { cwd, env, windowsHide: true })
  let output = ''
  child.stdout?.on('data', (chunk) => {
    output = `${output}${chunk}`.slice(-20_000)
  })
  child.stderr?.on('data', (chunk) => {
    output = `${output}${chunk}`.slice(-20_000)
  })
  child.once('error', (error) => {
    output = `${output}\n${label} start error: ${error.message}`.slice(-20_000)
  })
  const managed = { child, label, getOutput: () => output }
  children.push(managed)
  return managed
}

async function waitForReady(processHandle, url, timeoutMs = 30_000) {
  const deadline = Date.now() + timeoutMs
  let lastError = ''
  while (Date.now() < deadline) {
    if (processHandle.child.exitCode !== null) {
      throw new Error(
        `${processHandle.label} exited early (${processHandle.child.exitCode}).\n${processHandle.getOutput()}`,
      )
    }
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(1_500) })
      if (response.ok) return
      lastError = `HTTP ${response.status}`
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error)
    }
    await new Promise((resolve) => setTimeout(resolve, 250))
  }
  throw new Error(
    `${processHandle.label} was not ready at ${url} (${lastError}).\n${processHandle.getOutput()}`,
  )
}

async function stopManagedProcess({ child, label }) {
  if (child.exitCode !== null || child.signalCode !== null) return
  const exited = new Promise((resolve) => child.once('exit', resolve))
  if (process.platform === 'win32' && child.pid) {
    const stopped = spawnSync('taskkill.exe', ['/PID', String(child.pid), '/T', '/F'], {
      windowsHide: true, stdio: 'ignore',
    })
    if (stopped.status !== 0) child.kill()
  } else {
    child.kill()
  }
  await Promise.race([
    exited,
    new Promise((resolve) => setTimeout(resolve, 4_000)),
  ])
  if (child.exitCode === null && child.signalCode === null) {
    child.kill('SIGKILL')
    await Promise.race([
      exited,
      new Promise((resolve) => setTimeout(resolve, 1_000)),
    ])
  }
  if (child.exitCode === null && child.signalCode === null) {
    throw new Error(`Unable to stop dedicated acceptance process: ${label} (PID ${child.pid})`)
  }
}

async function main() {
  cleanupRoot = await mkdtemp(path.join(os.tmpdir(), 'kalai-phase55-playwright-'))
  assertInTempRoot(cleanupRoot)
  const databasePath = path.join(cleanupRoot, 'kalai-disposable-acceptance.db')
  const apiPort = await unusedLoopbackPort(new Set())
  const frontendPort = await unusedLoopbackPort(new Set([apiPort]))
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
    DEFAULT_TENANT_NAME: 'Acceptance Bootstrap',
    MEKANIC_EMAIL: '',
    MEKANIC_PASSWORD: '',
    GROQ_API_KEY: '',
    OPENAI_API_KEY: '',
    ANTHROPIC_API_KEY: '',
    GOOGLE_API_KEY: '',
    AZURE_OPENAI_API_KEY: '',
    HF_TOKEN: '',
    STORAGE_BACKEND: 'local',
    STORAGE_PATH: path.join(cleanupRoot, 'storage'),
    EMBEDDING_CACHE_DIR: path.join(cleanupRoot, 'embedding-cache'),
    KALAI_VITE_CACHE_DIR: path.join(cleanupRoot, 'vite-cache'),
    CORS_ORIGINS: frontendUrl,
    VITE_API_BASE: apiUrl,
  }
  const baseOptions = { cwd: backendRoot, env: environment }

  console.log(JSON.stringify({
    phase: 'isolated environment',
    database: databasePath,
    storage: environment.STORAGE_PATH,
    embeddingCache: environment.EMBEDDING_CACHE_DIR,
    apiUrl,
    frontendUrl,
    dotenv: environment.PYTHON_DOTENV_DISABLED,
    paidInferenceCredentials: 'disabled',
    developmentPortsPreserved: [8000, 5173],
  }))

  let primaryError
  let cleanupError
  try {
    runChecked(pythonExecutable, [supportScript, '--check-db'], baseOptions, 'Database isolation preflight')
    runChecked(pythonExecutable, ['-m', 'alembic', 'upgrade', 'head'], baseOptions, 'Fresh isolated migration')
    runChecked(pythonExecutable, [supportScript, '--bootstrap'], baseOptions, 'Synthetic Admin bootstrap')

    const backendProcess = startProcess(
      pythonExecutable,
      [supportScript, '--serve', '--host', '127.0.0.1', '--port', String(apiPort)],
      { cwd: backendRoot, env: environment, label: 'Dedicated acceptance API' },
    )
    const frontendProcess = startProcess(
      process.execPath,
      [viteCli, '--host', '127.0.0.1', '--port', String(frontendPort), '--strictPort'],
      { cwd: frontendRoot, env: environment, label: 'Dedicated acceptance frontend' },
    )
    await waitForReady(backendProcess, `${apiUrl}/__acceptance__/ready`)
    await waitForReady(frontendProcess, frontendUrl)

    const playwrightProcess = startProcess(
      process.execPath,
      [playwrightCli, 'test', '--config', playwrightConfig],
      { cwd: frontendRoot, env: environment, label: 'Playwright browser acceptance' },
    )
    const playwrightExit = await new Promise((resolve, reject) => {
      playwrightProcess.child.once('error', reject)
      playwrightProcess.child.once('exit', (code, signal) => resolve({ code, signal }))
    })
    if (playwrightExit.code !== 0) {
      let report = ''
      try {
        report = await readFile(reportPath, 'utf8')
      } catch {
        report = 'Playwright did not produce its JSON report.'
      }
      throw new Error(
        `Playwright acceptance failed (${playwrightExit.code ?? playwrightExit.signal}).\n${report}\n${JSON.stringify(
          children.filter((processHandle) => processHandle !== playwrightProcess).map((processHandle) => ({
            process: processHandle.label,
            output: processHandle.getOutput(),
          })),
        )}\n${playwrightProcess.getOutput()}`,
      )
    }

    const report = JSON.parse(await readFile(reportPath, 'utf8'))
    const result = JSON.parse(await readFile(resultPath, 'utf8'))
    console.log(JSON.stringify({
      phase: 'browser acceptance',
      status: result.status,
      playwrightTests: report.suites?.flatMap((suite) => suite.specs || [])
        .reduce((count, spec) => count + (spec.tests?.filter((item) => item.status === 'expected').length || 0), 0),
      result,
    }, null, 2))
  } catch (error) {
    primaryError = error
  } finally {
    for (const processHandle of [...children].reverse()) {
      try {
        await stopManagedProcess(processHandle)
      } catch (error) {
        cleanupError = cleanupError || error
      }
    }
    if (cleanupRoot) {
      try {
        assertInTempRoot(cleanupRoot)
        await rm(cleanupRoot, { recursive: true, force: true })
      } catch (error) {
        let removalError = error
        if (error?.code === 'EBUSY' || error?.code === 'EPERM') {
          await new Promise((resolve) => setTimeout(resolve, 500))
          try {
            await rm(cleanupRoot, { recursive: true, force: true })
            removalError = undefined
          } catch (retryError) {
            removalError = retryError
          }
        }
        cleanupError = cleanupError || removalError
      }
    }
    console.log(JSON.stringify({
      phase: 'cleanup',
      acceptanceResourcesRemoved: !cleanupError,
      acceptanceProcessesStopped: children.every((processHandle) => (
        processHandle.child.exitCode !== null || processHandle.child.signalCode !== null
      )),
      developmentPortsPreserved: [8000, 5173],
    }))
  }
  if (primaryError) {
    if (cleanupError) {
      console.error(`Acceptance cleanup also failed: ${cleanupError.message}`)
    }
    throw primaryError
  }
  if (cleanupError) throw cleanupError
}

main().catch((error) => {
  console.error(error instanceof Error ? error.stack || error.message : String(error))
  process.exitCode = 1
})
