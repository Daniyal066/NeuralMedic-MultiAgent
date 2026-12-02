BEGIN;

CREATE TABLE IF NOT EXISTS reasoning_paths (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES job_status(job_id),
    worker_name VARCHAR(100) NOT NULL,
    reasoning_jsonb JSONB NOT NULL,
    evidence_links_array TEXT[] DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_reasoning_paths_job ON reasoning_paths (job_id);
CREATE INDEX IF NOT EXISTS idx_job_status_pending
    ON job_status (created_at, job_id) WHERE status = 'PENDING';

COMMIT;
