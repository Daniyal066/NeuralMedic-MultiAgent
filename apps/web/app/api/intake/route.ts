import { NextResponse } from 'next/server';
import { z } from 'zod';

const intakeRequest = z.object({
  sessionId: z.string().uuid(),
  patientId: z.string().min(1).max(50),
  message: z.string().trim().min(1).max(4000),
});

export async function POST(request: Request) {
  const input = intakeRequest.safeParse(await request.json().catch(() => null));
  if (!input.success) {
    return NextResponse.json({ detail: 'Enter a valid intake message.' }, { status: 400 });
  }

  const { sessionId, patientId, message } = input.data;
  const url = process.env.INTERVIEW_URL || 'http://localhost:8001';
  try {
    const response = await fetch(`${url}/chat/${sessionId}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ patient_id: patientId, message }),
      signal: AbortSignal.timeout(30000),
    });
    if (!response.ok) {
      const detail = response.status === 409
        ? 'Another reply was saved. Please retry.'
        : 'The interview service could not save your reply.';
      return NextResponse.json({ detail }, { status: response.status });
    }
    return NextResponse.json(await response.json());
  } catch {
    return NextResponse.json({ detail: 'The interview service is unavailable.' }, { status: 503 });
  }
}
