import { spawn } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test as base } from '@playwright/test'

const root = fileURLToPath(new URL('../../', import.meta.url))

async function localDashboard({}, use) {
  const directory = await mkdtemp(join(tmpdir(), 'careerreach-browser-'))
  const processState = spawn(join(root, '.venv', 'Scripts', 'python.exe'), [
    '-m', 'desktop.cli', 'web', '--no-browser',
  ], {
    cwd: root,
    env: {
      ...process.env,
      CAREERREACH_STATE_DIR: join(directory, 'state'),
      CAREERREACH_WORKSPACE_DIR: join(directory, 'workspace'),
      CAREERREACH_FRONTEND_DIR: join(root, 'frontend', 'dist'),
      CAREERREACH_PORT: '18765',
    },
    windowsHide: true,
  })
  const stopped = new Promise((resolve) => processState.once('close', resolve))
  try {
    const url = await new Promise((resolve, reject) => {
      let output = ''
      let errors = ''
      const timeout = setTimeout(() => reject(new Error('CareerReach startup timed out: ' + errors)), 20000)
      processState.stderr.on('data', (chunk) => { errors += chunk })
      processState.once('error', (error) => { clearTimeout(timeout); reject(error) })
      processState.once('close', (code) => { clearTimeout(timeout); reject(new Error('Launcher exited: ' + code + ' ' + errors)) })
      processState.stdout.on('data', (chunk) => {
        output += chunk
        const match = output.match(/http:\/\/127\.0\.0\.1:\d+\r?\n/)
        if (match) {
          clearTimeout(timeout)
          resolve(match[0].trim())
        }
      })
    })
    await use(url)
  } finally {
    processState.kill()
    await stopped
    await rm(directory, { recursive: true, force: true, maxRetries: 5 })
  }
}

const test = base.extend({ dashboardUrl: [localDashboard, { scope: 'worker' }] })

test('built dashboard opens in Edge and uses the live local API', async ({ page, dashboardUrl }) => {
  const pageErrors = []
  page.on('pageerror', (error) => pageErrors.push(error.message))
  await page.goto(dashboardUrl)
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(page.getByText('Local server online')).toBeVisible()
  await expect(page.getByText('Ready', { exact: true })).toBeVisible()
  if (process.env.CAREERREACH_SCREENSHOT_DIR) {
    await page.screenshot({ path: join(process.env.CAREERREACH_SCREENSHOT_DIR, 'careerreach-overview.png') })
  }

  await page.getByRole('link', { name: 'Open settings' }).click()
  await expect(page.getByText('SQLite', { exact: true })).toBeVisible()
  await expect(page.getByText('Disabled', { exact: true })).toBeVisible()
  await page.getByLabel('Theme').selectOption('dark')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.getByText('SQLite', { exact: true })).toBeVisible()
  if (process.env.CAREERREACH_SCREENSHOT_DIR) {
    await page.screenshot({ path: join(process.env.CAREERREACH_SCREENSHOT_DIR, 'careerreach-settings-dark.png') })
  }
  await page.setViewportSize({ width: 390, height: 780 })
  await page.getByRole('button', { name: 'Toggle navigation' }).click()
  await page.getByRole('link', { name: 'Resumes' }).click()
  await expect(page.getByRole('heading', { name: 'Resumes is unavailable' })).toBeVisible()
  expect(pageErrors).toEqual([])
})

test('status and settings components show loading, failure and recovery', async ({ page, dashboardUrl }) => {
  let releaseReadiness
  const waiting = new Promise((resolve) => { releaseReadiness = resolve })
  let checkCount = 0
  await page.route('**/api/v1/ready', async (route) => {
    if (checkCount++ === 0) {
      await waiting
      await route.fulfill({ status: 503, json: { data: null, error: { code: 'not_ready' } } })
    } else {
      await route.continue()
    }
  })
  await page.goto(dashboardUrl)
  try {
    await expect(page.getByText('Checking…', { exact: true }).first()).toBeVisible()
  } finally {
    releaseReadiness()
  }
  await expect(page.getByRole('alert')).toContainText('A local service is unavailable')
  await page.getByRole('button', { name: 'Refresh' }).click()
  await expect(page.getByText('Ready', { exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)

  await page.getByRole('button', { name: 'Collapse sidebar' }).click()
  await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible()
  await page.route('**/api/v1/system', (route) => route.fulfill({ status: 503 }), { times: 1 })
  await page.getByRole('link', { name: 'Open settings' }).click()
  await expect(page.getByRole('alert')).toContainText('System information is unavailable')
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByText('SQLite', { exact: true })).toBeVisible()
})
