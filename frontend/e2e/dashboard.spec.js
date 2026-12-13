import { execFile, spawn } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'
import { expect, test as base } from '@playwright/test'

const root = fileURLToPath(new URL('../../', import.meta.url))
const execute = promisify(execFile)

async function localDashboard({}, use) {
  const directory = await mkdtemp(join(tmpdir(), 'careerreach-browser-'))
  const python = join(root, '.venv', 'Scripts', 'python.exe')
  const options = {
    cwd: root,
    env: {
      ...process.env,
      CAREERREACH_STATE_DIR: join(directory, 'state'),
      CAREERREACH_WORKSPACE_DIR: join(directory, 'workspace'),
      CAREERREACH_FRONTEND_DIR: join(root, 'frontend', 'dist'),
      CAREERREACH_PORT: '18765',
    },
    windowsHide: true,
  }
  const processState = spawn(python, ['-m', 'desktop.cli', 'web', '--no-browser'], options)
  const stopped = new Promise((resolve) => processState.once('close', resolve))
  try {
    await new Promise((resolve, reject) => {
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
    const { stdout } = await execute(python, ['-m', 'desktop.cli', 'url', '--access'], options)
    await use(stdout.trim())
  } finally {
    processState.kill()
    await stopped
    await rm(directory, { recursive: true, force: true, maxRetries: 5 })
  }
}

const test = base.extend({ dashboardUrl: localDashboard })

async function returningDashboard(page) {
  await page.route('**/api/v1/onboarding', (route) => route.fulfill({
    json: { data: { completed: true, completeness: 100, questions: [], default_resume: null } },
  }))
}

test('built dashboard opens in Edge and uses the live local API', async ({ page, dashboardUrl }) => {
  const pageErrors = []
  page.on('pageerror', (error) => pageErrors.push(error.message))
  await returningDashboard(page)
  await page.goto(dashboardUrl)
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(page.getByText('Local server online')).toBeVisible()
  await expect(page.getByText('Ready', { exact: true })).toBeVisible()

  await page.getByRole('link', { name: 'Open settings' }).click()
  await expect(page.getByText('SQLite', { exact: true })).toBeVisible()
  await expect(page.getByText('Disabled', { exact: true })).toBeVisible()
  await page.getByLabel('Theme').selectOption('dark')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.getByText('SQLite', { exact: true })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 780 })
  await page.getByRole('button', { name: 'Toggle navigation' }).click()
  await page.getByRole('link', { name: 'Resumes' }).click()
  await expect(page.getByRole('heading', { name: 'Resumes', exact: true })).toBeVisible()
  expect(pageErrors).toEqual([])
})

test('status and settings components show loading, failure and recovery', async ({ page, dashboardUrl }) => {
  await returningDashboard(page)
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

function fixturePdf(text) {
  const content = 'BT /F1 12 Tf 20 700 Td (' + text + ') Tj ET'
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    '<< /Length ' + content.length + ' >>\nstream\n' + content + '\nendstream',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ]
  let file = '%PDF-1.4\n'
  const offsets = ['0000000000 65535 f \n']
  for (const [index, object] of objects.entries()) {
    offsets.push(String(file.length).padStart(10, '0') + ' 00000 n \n')
    file += (index + 1) + ' 0 obj\n' + object + '\nendobj\n'
  }
  const start = file.length
  file += 'xref\n0 6\n' + offsets.join('') + 'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n' + start + '\n%%EOF\n'
  return Buffer.from(file)
}

test('profile and resume workflow requires approval and preserves saved details', async ({ page, dashboardUrl }) => {
  await page.goto(dashboardUrl)
  await expect(page).not.toHaveURL(/#launch=/)
  await page.getByRole('link', { name: 'Profile', exact: true }).click()
  await expect(page.getByText('No profile saved.')).toBeVisible()
  await page.getByLabel('Full name').fill('Sample Candidate')
  await page.getByRole('button', { name: 'Add education entry' }).click()
  await page.getByLabel('Institution').fill('Example College')
  await page.getByLabel('Target roles').fill('Software Engineer')
  await page.getByRole('button', { name: 'Save profile' }).click()
  await expect(page.getByRole('status')).toHaveText('Profile saved.')
  if (process.env.CAREERREACH_SCREENSHOT_DIR) {
    await page.getByRole('heading', { name: 'Profile', exact: true }).scrollIntoViewIfNeeded()
    await page.screenshot({ path: join(process.env.CAREERREACH_SCREENSHOT_DIR, 'careerreach-profile.png') })
  }

  await page.getByRole('link', { name: 'Resumes', exact: true }).click()
  await expect(page.getByText('No resumes yet.', { exact: false })).toBeVisible()
  const input = page.getByLabel('Resume file')
  await input.setInputFiles({ name: 'invalid.txt', mimeType: 'text/plain', buffer: Buffer.from('invalid') })
  await page.getByRole('button', { name: 'Upload resume' }).click()
  await expect(page.getByRole('alert')).toContainText('Choose a nonempty PDF or DOCX')
  await input.setInputFiles({ name: 'sample.pdf', mimeType: 'application/pdf', buffer: fixturePdf('Skills: Python, SQL') })
  await page.getByRole('button', { name: 'Upload resume' }).click()
  await expect(page.getByLabel('Extracted resume text')).toHaveText('Skills: Python, SQL')
  const approve = page.getByRole('button', { name: 'Approve selected updates' })
  await expect(approve).toBeDisabled()
  await page.getByRole('checkbox', { name: /Skill · Python/ }).check()
  await approve.click()
  await expect(page.getByText('Selected updates saved to your profile.')).toBeVisible()
  await page.getByLabel('Display name').fill('Backend resume')
  await page.getByLabel('Tags (comma-separated)').fill('Python, Backend')
  await page.getByRole('button', { name: 'Save resume details' }).click()
  await expect(page.getByText('Resume details saved.')).toBeVisible()
  await page.getByRole('button', { name: 'Set as default' }).click()
  await expect(page.getByText('Default resume updated.')).toBeVisible()
  if (process.env.CAREERREACH_SCREENSHOT_DIR) {
    await page.screenshot({ path: join(process.env.CAREERREACH_SCREENSHOT_DIR, 'careerreach-resume-review.png'), fullPage: true })
  }

  await input.setInputFiles({ name: 'second.pdf', mimeType: 'application/pdf', buffer: fixturePdf('Skills: Java') })
  await page.getByRole('button', { name: 'Upload resume' }).click()
  await expect(page.getByLabel('Extracted resume text')).toHaveText('Skills: Java')
  await expect(page.getByRole('button', { name: /Backend resume/ })).toBeVisible()
  await page.getByRole('button', { name: 'Delete resume', exact: true }).click()
  await page.getByRole('button', { name: 'Confirm resume deletion' }).click()
  await expect(page.getByText('Resume deleted.')).toBeVisible()
  await page.getByRole('link', { name: 'Profile', exact: true }).click()
  await page.reload()
  await expect(page.getByLabel('Full name')).toHaveValue('Sample Candidate')
  await expect(page.getByLabel('Institution')).toHaveValue('Example College')
  await expect(page.getByLabel('Skill name')).toHaveValue('Python')
  await expect(page.getByLabel('Skill name')).toHaveCount(1)
})

test('opening a private route without a launcher grant shows a locked workspace', async ({ page, dashboardUrl }) => {
  await page.goto(new URL('/profile', dashboardUrl).href)
  await expect(page.getByRole('alert')).toContainText('Open CareerReach from the launcher')
  await expect(page.getByLabel('Full name')).toHaveCount(0)
})

test('resume-first wizard restores progress and confirms the initial default', async ({ page, dashboardUrl }) => {
  async function screenshot(name) {
    if (process.env.CAREERREACH_ONBOARDING_SCREENSHOTS) {
      await page.screenshot({ path: join(process.env.CAREERREACH_ONBOARDING_SCREENSHOTS, name) })
    }
  }

  await page.goto(dashboardUrl)
  await expect(page.getByRole('heading', { name: 'Upload resume' })).toBeVisible()
  await screenshot('01-upload.png')
  await page.getByLabel('Onboarding resume').setInputFiles({
    name: 'candidate.pdf', mimeType: 'application/pdf', buffer: fixturePdf('Skills: Python, SQL'),
  })
  await page.getByRole('button', { name: 'Upload and continue' }).click()
  await expect(page.getByRole('heading', { name: 'Analyze resume' })).toBeVisible()
  await expect(page.getByText('Profile details are ready to review.')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Analyze resume' })).toBeVisible()
  await screenshot('02-analyze.png')
  await page.getByRole('button', { name: 'Continue to questions' }).click()
  await expect(page.getByRole('heading', { name: 'Complete missing information' })).toBeVisible()
  await page.getByLabel('What name should appear on your profile?').fill('Sample Candidate')
  await page.getByLabel('What roles are you targeting?').fill('Software Engineer')
  await screenshot('03-questions.png')
  await page.getByRole('button', { name: 'Save progress' }).click()
  await expect(page.getByText('Progress saved.')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Complete missing information' })).toBeVisible()
  await page.getByRole('button', { name: 'Continue to review' }).click()
  await expect(page.getByLabel('Skill name').first()).toHaveValue('Python')
  await expect(page.getByLabel('Full name')).toHaveValue('Sample Candidate')
  await page.getByText('Show extracted information and source text').click()
  await screenshot('04-review.png')
  await expect(page.getByRole('button', { name: 'Confirm profile' })).toBeDisabled()
  await page.getByLabel('I have reviewed this profile and want to save it.').check()
  await page.getByRole('button', { name: 'Confirm profile' }).click()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(page.getByText('candidate', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(page.getByRole('progressbar')).toHaveAttribute('value', '29')
})

test('manual onboarding is skippable and enters the dashboard', async ({ page, dashboardUrl }) => {
  await page.goto(dashboardUrl)
  await page.getByRole('button', { name: 'Continue without a resume' }).click()
  await page.getByRole('button', { name: 'Continue to questions' }).click()
  await page.getByLabel('What name should appear on your profile?').fill('Manual Candidate')
  await page.getByRole('button', { name: 'Continue to review' }).click()
  await expect(page.getByLabel('Full name')).toHaveValue('Manual Candidate')
  await page.getByLabel('I have reviewed this profile and want to save it.').check()
  await page.getByRole('button', { name: 'Confirm profile' }).click()
  await expect(page.getByText('No default resume selected.')).toBeVisible()
})
