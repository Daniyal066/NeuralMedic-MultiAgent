import { NextResponse } from 'next/server';
import { hasAdminSession } from '../../../lib/admin-session';

export async function GET() {
  if (!(await hasAdminSession())) {
    return NextResponse.json({ error: 'Sign in to continue' }, { status: 401 });
  }

  const FASTAPI_URL = process.env.FASTAPI_ORCHESTRATOR_URL || 'http://localhost:8000';

  try {
    const res = await fetch(`${FASTAPI_URL}/api/v1/sessions`, { cache: 'no-store' });
    if (res.ok) {
      const data = await res.json();
      return NextResponse.json(data, { headers: { 'Cache-Control': 'private, no-store' } });
    }
  } catch (error) {
    console.warn('Session feed is unavailable:', error);
  }

  return NextResponse.json({ error: 'Could not load sessions' }, { status: 502 });
}
