import { NextResponse } from 'next/server';
import { cookies } from 'next/headers';
import { adminCookieName } from '../../../../lib/admin-session';

export async function POST() {
  const cookieStore = await cookies();
  cookieStore.delete(adminCookieName);

  return NextResponse.json({ success: true, message: 'Logged out successfully' });
}
