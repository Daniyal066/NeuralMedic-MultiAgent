'use client';

import { FormEvent, useState } from 'react';

type Turn = { speaker: 'You' | 'Interview agent'; text: string };

export default function IntakePage() {
  const [identity, setIdentity] = useState<{ sessionId: string; patientId: string }>();
  const [message, setMessage] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [status, setStatus] = useState<'ready' | 'sending' | 'complete'>('ready');
  const [error, setError] = useState('');

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (status !== 'ready' || !message.trim()) return;

    const session = identity ?? {
      sessionId: crypto.randomUUID(),
      patientId: 'demo-' + crypto.randomUUID(),
    };
    setIdentity(session);
    setStatus('sending');
    setError('');
    try {
      const response = await fetch('/api/intake', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...session, message }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'The reply could not be saved.');
      setTurns([...turns, { speaker: 'You', text: message }, { speaker: 'Interview agent', text: data.reply }]);
      setMessage('');
      setStatus(data.status === 'complete' ? 'complete' : 'ready');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The reply could not be saved.');
      setStatus('ready');
    }
  }

  return (
    <main className="mx-auto max-w-2xl space-y-6 px-5 py-12">
      <header className="space-y-2">
        <h1 className="text-3xl font-semibold">Clinical intake demo</h1>
        <p className="text-slate-300">Use fictional symptoms and medical history for this demo.</p>
      </header>
      <ol aria-label="Intake conversation" aria-live="polite" className="space-y-3">
        {turns.map((turn, index) => (
          <li key={index} className="rounded-lg bg-slate-900 px-4 py-3">
            <p className="text-sm font-medium text-cyan-300">{turn.speaker}</p>
            <p className="whitespace-pre-wrap break-words">{turn.text}</p>
          </li>
        ))}
      </ol>
      {status === 'complete' ? (
        <p role="status" className="text-emerald-300">Intake saved. Specialist analysis is queued.</p>
      ) : (
        <form onSubmit={send} className="space-y-3">
          <label htmlFor="intake-message" className="block">
            {turns.length ? 'Your reply' : 'What symptoms are you reporting?'}
          </label>
          <textarea
            id="intake-message"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            required
            maxLength={4000}
            disabled={status === 'sending'}
            rows={4}
            className="w-full rounded-lg border border-slate-600 bg-slate-900 p-3"
          />
          <button
            disabled={status === 'sending' || !message.trim()}
            className="rounded-lg bg-cyan-300 px-4 py-2 font-medium text-slate-950 disabled:opacity-50"
          >
            {status === 'sending' ? 'Sending…' : 'Send reply'}
          </button>
        </form>
      )}
      {error && <p role="alert" className="text-red-300">{error}</p>}
    </main>
  );
}
