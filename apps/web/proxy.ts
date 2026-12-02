import { NextRequest, NextResponse } from 'next/server';
import { adminCookieName, isAdminSession } from './lib/admin-session';

export function proxy(request: NextRequest) {
  const signedIn = isAdminSession(request.cookies.get(adminCookieName)?.value);
  if (request.nextUrl.pathname === '/admin/login') {
    return signedIn ? NextResponse.redirect(new URL('/admin', request.url)) : NextResponse.next();
  }
  return signedIn ? NextResponse.next() : NextResponse.redirect(new URL('/admin/login', request.url));
}

export const config = {
  matcher: ['/admin/:path*'],
};
