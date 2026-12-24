import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'

/**
 * Sends signed-out people to the sign-in page, only for the pages listed below. Everything else is
 * open: the public pages, and wrong addresses, which get the "not found" page.
 *
 * The session itself lives in localStorage and the API checks every request. This flag cookie, set
 * at sign-in, only saves signed-out people from seeing an empty app.
 */
export function middleware(request: NextRequest) {
  if (request.cookies.get('ifa_access')?.value) return NextResponse.next()

  const url = request.nextUrl.clone()
  url.pathname = '/login'
  url.search = ''
  url.searchParams.set('next', request.nextUrl.pathname + request.nextUrl.search)
  return NextResponse.redirect(url)
}

// Add every new section of the app here. Next reads this at build time, so it has to be a plain list.
export const config = {
  matcher: [
    '/dashboard/:path*',
    '/ask/:path*',
    '/investigations/:path*',
    '/documents/:path*',
    '/goals/:path*',
    '/datasets/:path*',
    '/dashboards/:path*',
    '/settings/:path*',
  ],
}
