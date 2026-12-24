import { copyFileSync, existsSync, mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const dashboardRoot = resolve(here, '..')
const repoRoot = resolve(dashboardRoot, '..')
const publicDir = resolve(dashboardRoot, 'public')

const reportSrc = resolve(repoRoot, 'output', 'triage_report.json')
const inboxSrc = resolve(repoRoot, 'output', 'client-inbox.redacted.json')

if (!existsSync(reportSrc) || !existsSync(inboxSrc)) {
  console.error('Missing pipeline output. Run `python -m src.run` from the repo root first.')
  process.exit(1)
}

mkdirSync(publicDir, { recursive: true })
copyFileSync(reportSrc, resolve(publicDir, 'triage_report.json'))
copyFileSync(inboxSrc, resolve(publicDir, 'client-inbox.json'))
console.log('Copied redacted triage data into dashboard/public')
