BEGIN;

CREATE TABLE IF NOT EXISTS sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id VARCHAR(50) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

DO $$
BEGIN
    CREATE TYPE job_status_enum AS ENUM ('PENDING', 'PROCESSING', 'DONE', 'FAILED');
EXCEPTION WHEN duplicate_object THEN
    NULL;
END $$;

CREATE TABLE IF NOT EXISTS job_status (
    job_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES sessions(id),
    worker_type VARCHAR(50) NOT NULL,
    status job_status_enum NOT NULL DEFAULT 'PENDING',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_job_status_session ON job_status (session_id);

CREATE OR REPLACE VIEW admin_task_feed AS
SELECT id::text, patient_id::text, agent_name::text, status::text,
       priority::text, created_at
FROM agent_tasks
UNION ALL
SELECT j.job_id::text, s.patient_id::text, j.worker_type::text,
       CASE j.status
           WHEN 'PENDING' THEN 'QUEUED'
           WHEN 'DONE' THEN 'COMPLETED'
           ELSE j.status::text
       END,
       'NORMAL'::text, j.created_at
FROM job_status AS j
JOIN sessions AS s ON s.id = j.session_id;

COMMIT;
