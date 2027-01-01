// Opens the site in a real browser and makes the first visit a new person makes: open the demo with one
// click and turn it into an account, read the example, sign up, load the sample shop, investigate it, write down the outcome, share a dashboard, sign out
// and in again.
//
//   1. python scripts/run_local.py          in apps/backend
//   2. npm run build:local && npm run start:local
//   3. npm run test:browser
//
// SITE is the address to test (http://localhost:3000). It makes an account, so only local addresses are allowed.
// CHROME is the browser to use, when it is not in the usual place.
import { randomBytes } from 'node:crypto'
import { existsSync, mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const SITE = process.env.SITE ?? 'http://localhost:3000'
if (!['localhost', '127.0.0.1'].includes(new URL(SITE).hostname)) throw new Error('This test makes an account. Run it on a local address only.')

const chrome = [
  process.env.CHROME,
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((path) => path && existsSync(path))
if (!chrome) throw new Error('No browser found. Set CHROME to its path.')

const PICTURES = fileURLToPath(new URL('./failures/', import.meta.url))
const person = {
  name: 'Robin Tester',
  email: `robin-${randomBytes(5).toString('hex')}@example.com`,
  password: randomBytes(12).toString('base64url'),
}

/** For the account that the demo becomes. */
const keeper = { ...person, name: 'Kim Keeper', email: `kim-${randomBytes(5).toString('hex')}@example.com` }

const browser = await puppeteer.launch({ executablePath: chrome, args: ['--no-first-run', '--enable-unsafe-swiftshader'] })
const context = await browser.createBrowserContext()
const page = await context.newPage()
page.setDefaultTimeout(20_000)
await page.setViewport({ width: 1280, height: 860 })

// A failed request to our own API or an error in the console fails the step it happens in.
let problems = []
page.on('pageerror', (e) => problems.push(String(e)))
page.on('console', (m) => m.type() === 'error' && !m.text().includes('Failed to load resource') && problems.push(m.text()))
page.on('response', (r) => r.status() >= 400 && !expected.has(r.status()) && problems.push(`${r.status()} ${r.url()}`))
const expected = new Set()

/** The Brief has read its data once the headline has a figure in it. */
const firstFinding = () => page.waitForFunction(() => /\d/.test(document.querySelector('h1')?.innerText ?? ''), { timeout: 60_000 })
const at = (path) => page.waitForFunction((p) => location.pathname === p || (p.endsWith('/') && location.pathname.startsWith(p)), {}, path)
const reads = (text, where = page) => where.waitForFunction((t) => document.body.innerText.includes(t), {}, text)
const open = (path) => page.goto(SITE + path, { waitUntil: 'networkidle2' })

async function press(name) {
  const found = await page.waitForFunction((wanted) => {
    const seen = [...document.querySelectorAll('button, a, [role=menuitem]')].filter((e) => e.getClientRects().length && !e.disabled)
    const label = (e) => (e.getAttribute('aria-label') ?? e.innerText).trim()
    const match = seen.find((e) => label(e) === wanted) ?? seen.find((e) => label(e).startsWith(wanted))
    match?.scrollIntoView({ block: 'center' })
    return match ?? null
  }, {}, name)
  await found.asElement().click()
}

async function fill(selector, value) {
  const field = await page.waitForSelector(selector)
  await field.evaluate((e) => { e.focus(); e.select() })
  await field.type(value)
}

const steps = {
  async 'public pages open on a phone and a computer'() {
    for (const width of [390, 1280]) {
      await page.setViewport({ width, height: 860 })
      for (const path of ['/', '/example', '/accuracy', '/login', '/register', '/forgot-password']) {
        await open(path)
        const { title, extra } = await page.evaluate(() => ({
          title: document.querySelector('h1')?.innerText ?? '',
          extra: document.documentElement.scrollWidth - innerWidth,
        }))
        if (!title) problems.push(`${path} has no heading`)
        if (extra > 1) problems.push(`${path} is ${extra}px too wide at ${width}px`)
      }
    }
  },
  async 'one click opens the demo with a finding in it'() {
    await open('/')
    await press('Open the demo')
    await at('/dashboard')
    await firstFinding()
    await reads('This is a demo with made-up data')
  },
  async 'the demo says what needs an account'() {
    await open('/settings/team')
    await reads('Create an account to invite people')
    await open('/register')
    await at('/settings') // where the demo can be kept
  },
  async 'keeping the demo makes it an account with the same data'() {
    await fill('input[autocomplete=name]', keeper.name)
    await fill('input[type=email]', keeper.email)
    await fill('input[type=password]', keeper.password)
    await page.keyboard.press('Enter')
    await at('/dashboard')
    await firstFinding()
    await page.waitForFunction(() => !document.body.innerText.includes('This is a demo'))
    await press('Account menu')
    await press('Sign out')
    await at('/login')
  },
  async 'a page of the app asks a visitor to sign in'() {
    await open('/goals')
    await at('/login')
  },
  async 'signing up leads to the Brief'() {
    await open('/register')
    await fill('input[autocomplete=name]', person.name)
    await fill('input[type=email]', person.email)
    await fill('input[type=password]', person.password)
    await page.keyboard.press('Enter')
    await at('/dashboard')
  },
  async 'the sample shop gives a first finding'() {
    const sample = await page.waitForFunction(() => [...document.querySelectorAll('button')].find((b) => /sample/i.test(b.innerText) && !b.disabled))
    await sample.asElement().click()
    await firstFinding()
  },
  async 'investigating it ends with checks and queries'() {
    await press('See where it came from')
    await at('/investigations/')
    await page.waitForFunction(() => /Trying to prove it wrong/.test(document.body.innerText), { timeout: 60_000 })
    await reads('Receipts')
  },
  async 'what it turned out to be is kept'() {
    // Not the example in the hint, which the page shows while nothing is saved.
    const outcome = 'The warehouse was closed for two days'
    await fill('#outcome', outcome)
    // The page shows the text before the server has it, so wait for the answer.
    await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/outcome') && r.request().method() === 'PUT' && r.ok()),
      press('Save'),
    ])
    await page.reload({ waitUntil: 'networkidle2' })
    await reads('What it turned out to be')
    await reads(outcome)
  },
  async 'a dashboard starts from the dataset'() {
    await open('/dashboards')
    await press((await page.evaluate(() => document.body.innerText.includes('Make a dashboard'))) ? 'Make a dashboard' : 'New dashboard')
    const from = await page.waitForSelector('[role=dialog] select')
    await from.select(await from.$$eval('option', (all) => all.map((o) => o.value).find(Boolean)))
    await fill('[role=dialog] input', 'Weekly figures')
    await press('Make the dashboard') // off until the dataset has been looked at
    await at('/dashboards/')
    await page.waitForSelector('button[aria-label^="Change "]')
  },
  async 'a visitor can open its link'() {
    await press('Share')
    await press('Make a link')
    const link = await (await page.waitForSelector('[role=dialog] a[target=_blank]')).evaluate((a) => a.href)
    await page.keyboard.press('Escape')
    const other = await browser.createBrowserContext()
    const visitor = await other.newPage()
    await visitor.goto(link, { waitUntil: 'networkidle2' })
    await reads('Weekly figures', visitor)
    await reads('Data to', visitor)
    await other.close()
  },
  async 'signing out, a wrong password, and signing in'() {
    await open('/goals')
    await press('Account menu')
    await press('Sign out')
    await page.waitForFunction(() => !location.pathname.startsWith('/goals'))
    await open('/login')
    expected.add(401)
    await fill('input[type=email]', person.email)
    await fill('input[type=password]', 'not-the-password')
    await page.keyboard.press('Enter')
    await reads('do not match')
    await fill('input[type=password]', person.password)
    await page.keyboard.press('Enter')
    await at('/dashboard')
  },
}

let failed = 0
for (const [name, step] of Object.entries(steps)) {
  problems = []
  const start = Date.now()
  try {
    await step()
    if (problems.length) throw new Error([...new Set(problems)].join('\n       '))
    console.log(`ok     ${name} (${((Date.now() - start) / 1000).toFixed(1)} s)`)
  } catch (error) {
    failed += 1
    mkdirSync(PICTURES, { recursive: true })
    await page.screenshot({ path: `${PICTURES}${name.replace(/\W+/g, '-')}.png` }).catch(() => {})
    console.error(`FAILED ${name}, on ${page.url()}\n       ${error.message}`)
    // The later steps need the account and the data, so they would only repeat this failure.
    if (failed && name.startsWith('signing up')) break
  }
}
await browser.close()
if (failed) console.error(`${failed} of ${Object.keys(steps).length} steps failed. Pictures are in tests/failures.`)
process.exit(failed ? 1 : 0)
