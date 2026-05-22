import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'

const PUBLIC_PATHS = [
  '/login',
  '/register',
  '/d/',          // public dashboard share pages
  '/_next',
  '/favicon',
  '/api/',        // Next.js API routes (if any)
]

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl

  // Allow public paths through without a token check.
  if (PUBLIC_PATHS.some((p) => pathname.startsWith(p)) || pathname === '/') {
    return NextResponse.next()
  }

  // Only gate paths under /(app)/ — identified by not starting with (auth)/ prefixes.
  // The app uses cookie-less token storage (localStorage), so we rely on a short-lived
  // cookie set on login to let middleware do a server-side gate.
  const token = request.cookies.get('ifa_access')?.value

  if (!token && !pathname.startsWith('/login')) {
    const url = request.nextUrl.clone()
    url.pathname = '/login'
    url.searchParams.set('next', pathname)
    return NextResponse.redirect(url)
  }

  return NextResponse.next()
}

export const config = {
  // Run on every route except static assets and Next internals.
  matcher: ['/((?!_next/static|_next/image|favicon.ico).*)'],
}
