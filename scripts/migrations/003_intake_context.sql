BEGIN;

CREATE TABLE IF NOT EXISTS healthcare (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id VARCHAR(50) NOT NULL,
    session_id VARCHAR(50) NOT NULL UNIQUE,
    symptoms_text TEXT,
    medical_history TEXT,
    doctor_notes TEXT,
    transcript TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    symptoms_embedding VECTOR(384),
    history_embedding VECTOR(384),
    notes_embedding VECTOR(384)
);

CREATE INDEX IF NOT EXISTS idx_outbox_aggregate_event ON outbox_events (aggregate_id, event_type);

COMMIT;
