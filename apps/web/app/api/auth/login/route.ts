import { timingSafeEqual, createHash } from 'node:crypto';
import { NextResponse } from 'next/server';
import { adminCookieName, createAdminSession, sessionDuration } from '../../../../lib/admin-session';

function matches(actual: unknown, expected: string) {
  if (typeof actual !== 'string' || actual.length > 1024) return false;
  const hash = (value: string) => createHash('sha256').update(value).digest();
  return timingSafeEqual(hash(actual), hash(expected));
}

export async function POST(request: Request) {
  const body = await request.json().catch(() => null);
  const username = process.env.ADMIN_USERNAME;
  const password = process.env.ADMIN_PASSWORD;
  if (!username || !password) {
    return NextResponse.json({ error: 'Admin login is unavailable' }, { status: 503 });
  }
  if (!matches(body?.username, username) || !matches(body?.password, password)) {
    return NextResponse.json({ error: 'Invalid credentials' }, { status: 401 });
  }

  const token = createAdminSession();
  if (!token) {
    return NextResponse.json({ error: 'Admin login is unavailable' }, { status: 503 });
  }
  const response = NextResponse.json({ success: true });
  response.cookies.set(adminCookieName, token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'strict',
    path: '/',
    maxAge: sessionDuration,
  });
  return response;
}
