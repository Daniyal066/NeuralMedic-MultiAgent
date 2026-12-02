import { NextResponse } from 'next/server';
import { z } from 'zod';

const identity = z.object({
  sessionId: z.string().uuid(),
  patientId: z.string().min(1).max(50),
});

const intakeRequest = identity.extend({
  kind: z.literal('chat').default('chat'),
  message: z.string().trim().min(1).max(4000),
});

const followUpRequest = identity.extend({
  kind: z.literal('follow-up'),
  followUp: z.object({
    vital_signs: z.string().trim().max(400),
    medications: z.string().trim().max(400),
    allergies: z.string().trim().max(400),
  }).refine((fields) => Object.values(fields).some(Boolean)),
});

export async function POST(request: Request) {
  const input = z.union([intakeRequest, followUpRequest]).safeParse(await request.json().catch(() => null));
  if (!input.success) {
    return NextResponse.json({ detail: 'Enter a valid intake message.' }, { status: 400 });
  }

  const { sessionId, patientId } = input.data;
  const followUp = input.data.kind === 'follow-up';
  const body = input.data.kind === 'follow-up' ? input.data.followUp : { message: input.data.message };
  const url = process.env.INTERVIEW_URL || 'http://localhost:8001';
  try {
    const response = await fetch(`${url}/chat/${sessionId}${followUp ? '/follow-up' : ''}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ patient_id: patientId, ...body }),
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
