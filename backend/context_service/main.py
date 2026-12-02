from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import asyncpg
import redis.asyncio as redis
import os
import json
from contextlib import asynccontextmanager
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://neuralmedic_user:neuralmedic_password@localhost:5432/neuralmedic_db")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        app.state.pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=10)
    except Exception as e:
        print(f"PostgreSQL connection warning: {e}")
        app.state.pool = None
    yield
    if getattr(app.state, "pool", None):
        await app.state.pool.close()

app = FastAPI(title="NeuralMedic Context Service", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def health_check():
    redis_status = "disconnected"
    try:
        r = redis.from_url(REDIS_URL)
        if await r.ping():
            redis_status = "connected"
        await r.aclose()
    except Exception:
        pass
        
    return {
        "status": "healthy",
        "redis": redis_status,
        "postgres": "ready" if getattr(app.state, "pool", None) else "disconnected"
    }

@app.get("/api/v1/tasks")
async def get_tasks():
    if not getattr(app.state, "pool", None):
        try:
            app.state.pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=10)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Database connection error: {e}")

    try:
        async with app.state.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, patient_id, agent_name, status, priority, created_at "
                "FROM admin_task_feed ORDER BY created_at DESC NULLS LAST, id"
            )
            
        tasks = [
            {
                "id": row["id"],
                "patientId": row["patient_id"],
                "agent": row["agent_name"],
                "status": row["status"],
                "priority": row["priority"],
                "createdAt": row["created_at"].isoformat() if row["created_at"] else None,
            }
            for row in rows
        ]
        
        active_count = sum(1 for t in tasks if t["status"] in ["PROCESSING", "QUEUED"])
        
        redis_status = "Connected"
        try:
            r = redis.from_url(REDIS_URL)
            await r.ping()
            await r.aclose()
        except Exception:
            redis_status = "Disconnected"

        return {
            "stats": {
                "activeTasks": active_count,
                "redisStatus": redis_status,
                "vectorDbStatus": "pgvector Active"
            },
            "tasks": tasks
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/v1/sessions")
async def get_sessions():
    if not getattr(app.state, "pool", None):
        try:
            app.state.pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=10)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Database connection error: {e}")

    try:
        async with app.state.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT session_id, patient_id, chief_complaint, triage_score, risk_level, extracted_symptoms, transcript FROM clinical_sessions ORDER BY created_at DESC"
            )
            intake_rows = await conn.fetch("""
                SELECT s.id, s.patient_id, h.symptoms_text, h.medical_history, h.transcript,
                       COALESCE(findings.items, '[]'::jsonb) AS findings,
                       COALESCE(findings.failed, false) AS failed
                FROM sessions AS s
                JOIN healthcare AS h ON h.session_id = s.id::text
                LEFT JOIN LATERAL (
                    SELECT jsonb_agg(jsonb_build_object(
                               'worker', j.worker_type,
                               'availableInputs', r.reasoning_jsonb->'available_inputs',
                               'missingInputs', r.reasoning_jsonb->'missing_inputs'
                           ) ORDER BY j.worker_type) FILTER (WHERE j.status = 'DONE' AND r.id IS NOT NULL) AS items,
                           bool_or(j.status = 'FAILED') AS failed
                    FROM job_status AS j
                    LEFT JOIN reasoning_paths AS r ON r.job_id = j.job_id
                    WHERE j.session_id = s.id
                ) AS findings ON true
                ORDER BY s.created_at DESC, s.id
            """)
            
        sessions = []
        for row in rows:
            symptoms = row["extracted_symptoms"]
            if isinstance(symptoms, str):
                symptoms = json.loads(symptoms)
            
            transcript = row["transcript"]
            if isinstance(transcript, str):
                transcript = json.loads(transcript)

            sessions.append({
                "sessionId": row["session_id"],
                "patientId": row["patient_id"],
                "chiefComplaint": row["chief_complaint"],
                "triageScore": row["triage_score"],
                "extractedEntities": {
                    "symptoms": symptoms or [],
                    "riskLevel": row["risk_level"]
                },
                "transcript": transcript or []
            })

        for row in intake_rows:
            transcript = [
                {"speaker": "Patient" if turn["role"] == "user" else "Agent", "text": turn["content"]}
                for turn in json.loads(row["transcript"] or "[]")
                if turn["role"] in ("user", "assistant")
            ]
            findings = json.loads(row["findings"])
            missing = sorted({field for finding in findings for field in finding["missingInputs"] or []})
            if row["failed"]:
                review_status = "JOB_FAILED"
            elif not row["symptoms_text"]:
                review_status = "INTAKE_IN_PROGRESS"
            elif len({finding["worker"] for finding in findings}) < 4:
                review_status = "ANALYSIS_IN_PROGRESS"
            else:
                review_status = "FOLLOW_UP_NEEDED" if missing else "READY_FOR_REVIEW"
            sessions.append({
                "sessionId": str(row["id"]),
                "patientId": row["patient_id"],
                "chiefComplaint": row["symptoms_text"] or "Intake in progress",
                "triageScore": "Synthetic intake",
                "extractedEntities": {
                    "symptoms": [row["symptoms_text"]] if row["symptoms_text"] else [],
                    "medicalHistory": row["medical_history"],
                    "riskLevel": "Clinical risk unassessed",
                },
                "transcript": transcript,
                "review": {"status": review_status, "findings": findings, "missingInputs": missing},
            })

        return {"sessions": sessions}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
