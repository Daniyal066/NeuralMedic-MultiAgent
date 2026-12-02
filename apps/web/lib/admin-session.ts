import { cookies } from 'next/headers';
import { createHmac, timingSafeEqual } from 'node:crypto';

export const adminCookieName = 'auth_token';
export const sessionDuration = 60 * 60 * 8;

function sign(expiry: string) {
  const key = process.env.ADMIN_SESSION_SECRET;
  if (!key || key.length < 32) return null;
  return createHmac('sha256', key).update(expiry).digest('base64url');
}

export function createAdminSession() {
  const expiry = String(Math.floor(Date.now() / 1000) + sessionDuration);
  const signature = sign(expiry);
  return signature && `${expiry}.${signature}`;
}

export function isAdminSession(token: string | undefined): boolean {
  if (!token || !/^\d{1,12}\.[A-Za-z0-9_-]{43}$/.test(token)) return false;
  const [expiry, signature] = token.split('.');
  const now = Math.floor(Date.now() / 1000);
  if (Number(expiry) <= now || Number(expiry) > now + sessionDuration) return false;

  const expected = sign(expiry);
  return expected !== null && timingSafeEqual(Buffer.from(signature), Buffer.from(expected));
}

export async function hasAdminSession() {
  return isAdminSession((await cookies()).get(adminCookieName)?.value);
}
