'use client';

import { FormEvent, useState } from 'react';

type Turn = { speaker: 'You' | 'Interview agent'; text: string };
const followUpFields = {
  vital_signs: 'Fictional vital signs',
  medications: 'Fictional medication list',
  allergies: 'Fictional allergy list',
};

export default function IntakePage() {
  const [identity, setIdentity] = useState<{ sessionId: string; patientId: string }>();
  const [message, setMessage] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [status, setStatus] = useState<'ready' | 'sending' | 'complete'>('ready');
  const [error, setError] = useState('');
  const [followUpSaved, setFollowUpSaved] = useState(false);
  const [sendingFollowUp, setSendingFollowUp] = useState(false);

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

  async function sendFollowUp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!identity || sendingFollowUp) return;
    const form = event.currentTarget;
    const followUp = Object.fromEntries(new FormData(form));
    setSendingFollowUp(true);
    setError('');
    try {
      const response = await fetch('/api/intake', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...identity, kind: 'follow-up', followUp }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'The follow-up could not be saved.');
      form.reset();
      setFollowUpSaved(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The follow-up could not be saved.');
    } finally {
      setSendingFollowUp(false);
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
        <form onSubmit={sendFollowUp} className="space-y-4">
          <p role="status" className="text-emerald-300">
            {followUpSaved ? 'Follow-up saved. Specialist checks will refresh.' : 'Intake saved. Specialist checks are queued.'}
          </p>
          <h2 className="font-semibold">Add follow-up information</h2>
          {Object.entries(followUpFields).map(([name, label]) => (
            <label key={name} className="block space-y-1">
              <span>{label}</span>
              <input name={name} maxLength={400} disabled={sendingFollowUp} className="block w-full rounded-lg border border-slate-600 bg-slate-900 p-3" />
            </label>
          ))}
          <button disabled={sendingFollowUp} className="rounded-lg bg-cyan-300 px-4 py-2 font-medium text-slate-950 disabled:opacity-50">
            {sendingFollowUp ? 'Saving…' : 'Save follow-up'}
          </button>
        </form>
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
