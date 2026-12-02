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
                "vectorSimilarity": 0.942,
                "extractedEntities": {
                    "symptoms": symptoms,
                    "riskLevel": row["risk_level"]
                },
                "transcript": transcript
            })
        
        return {"sessions": sessions}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
