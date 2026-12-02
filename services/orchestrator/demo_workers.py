"""Run data-availability checks for the local synthetic intake pipeline."""

import asyncio
import json
import logging

from main import get_db_pool

logger = logging.getLogger(__name__)

REQUIRED_INPUTS = {
    "pathology_hunter": ("reported symptoms",),
    "biometric_analyst": ("measured vital signs",),
    "risk_calculator": ("reported symptoms", "reported medical history", "measured vital signs"),
    "pharmacology_agent": ("reported medical history", "medication list", "allergy list"),
}


async def process_job(pool) -> bool:
    async with pool.acquire() as db, db.transaction():
        job = await db.fetchrow("""
            SELECT j.job_id, j.worker_type, context.symptoms_text, context.medical_history,
                   context.follow_up_inputs
            FROM job_status AS j
            JOIN healthcare AS context ON context.session_id = j.session_id::text
            WHERE j.status = 'PENDING' AND j.worker_type = ANY($1::text[])
            ORDER BY j.created_at, j.job_id
            LIMIT 1
            FOR UPDATE OF j SKIP LOCKED
        """, list(REQUIRED_INPUTS))
        if job is None:
            return False

        reported = {
            **json.loads(job["follow_up_inputs"]),
            "reported symptoms": job["symptoms_text"],
            "reported medical history": job["medical_history"],
        }
        inputs = REQUIRED_INPUTS[job["worker_type"]]
        available = [field for field in inputs if reported.get(field, "") and reported[field].strip()]
        result = {
            "mode": "synthetic",
            "available_inputs": available,
            "missing_inputs": [field for field in inputs if field not in available],
        }
        await db.execute("""
            INSERT INTO reasoning_paths (job_id, worker_name, reasoning_jsonb)
            VALUES ($1, $2, $3)
        """, job["job_id"], job["worker_type"], json.dumps(result))
        await db.execute("UPDATE job_status SET status = 'DONE' WHERE job_id = $1", job["job_id"])
        return True


async def run():
    while True:
        try:
            if await process_job(await get_db_pool()):
                continue
        except Exception:
            logger.exception("Could not process a synthetic specialist job")
        await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(run())
