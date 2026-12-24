// Runs the site against the local API from apps/backend/scripts/run_local.py.
// .env.local may point at a deployed API, and variables set here win over that file,
// so local testing never touches real accounts. Google's client ID is public and is left alone:
// the button shows, and works once the local API has GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.
// Set LOCAL_API when port 8000 is taken, for the build as well, and PORT for the site.
// `node scripts/dev-local.mjs build`, then `start`, serves a built copy, which needs far less memory.
import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const next = fileURLToPath(new URL('../node_modules/next/dist/bin/next', import.meta.url))

const command = process.argv[2] ?? 'dev'
const port = command === 'build' ? [] : ['-p', process.env.PORT ?? '3000']

const child = spawn(process.execPath, [next, command, ...port], {
  cwd: root,
  stdio: 'inherit',
  env: {
    ...process.env,
    NEXT_PUBLIC_API_URL: process.env.LOCAL_API ?? 'http://localhost:8000',
  },
})
child.on('exit', (code) => process.exit(code ?? 0))
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal))
