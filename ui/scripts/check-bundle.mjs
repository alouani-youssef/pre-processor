// Fails when the entry chunk of the built Studio carries Recharts or grows past the
// budget: views (and Recharts with Models) must stay lazily loaded.
// Usage: npm run build && node scripts/check-bundle.mjs   (from ui/)
import { readFileSync, statSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const MAX_ENTRY_BYTES = 400 * 1024
const dist = join(dirname(fileURLToPath(import.meta.url)), '..', 'dist')

let html
try {
  html = readFileSync(join(dist, 'index.html'), 'utf8')
} catch {
  console.error('check-bundle: dist/index.html not found; run `npm run build` first')
  process.exit(1)
}
const match = html.match(/<script[^>]*type="module"[^>]*src="([^"]+)"/)
if (!match) {
  console.error('check-bundle: no module entry script in dist/index.html')
  process.exit(1)
}
const entry = join(dist, match[1].replace(/^\/ui\//, '').replace(/^\//, ''))
const size = statSync(entry).size
const code = readFileSync(entry, 'utf8')
const problems = []
if (/recharts/i.test(code)) problems.push('the entry chunk contains Recharts')
if (size > MAX_ENTRY_BYTES) problems.push(`the entry chunk is ${(size / 1024).toFixed(0)} KB (budget ${MAX_ENTRY_BYTES / 1024} KB)`)
if (problems.length > 0) {
  console.error(`check-bundle: ${problems.join('; ')}`)
  process.exit(1)
}
console.log(`check-bundle: ok (entry ${(size / 1024).toFixed(0)} KB, no Recharts)`)
