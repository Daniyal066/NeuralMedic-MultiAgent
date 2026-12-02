import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager

import asyncpg
import redis.asyncio as redis
from fastapi import FastAPI
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("orchestrator-service")

# Configuration
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "neuralmedic")
DB_USER = os.getenv("DB_USER", "admin")
DB_PASSWORD = os.getenv("DB_PASS", "password")

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_CHANNEL = "job_queue"

# Database Connection Pool
db_pool = None

async def get_db_pool():
    global db_pool
    if not db_pool:
        dsn = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
        try:
            db_pool = await asyncpg.create_pool(dsn)
            logger.info("Connected to PostgreSQL")
        except Exception as e:
            logger.error(f"Failed to connect to PostgreSQL: {e}")
            raise
    return db_pool

async def create_jobs(session_id: str):
    """Create any missing initial specialist jobs for a session."""
    workers = (
        "pathology_hunter",
        "biometric_analyst",
        "risk_calculator",
        "pharmacology_agent",
    )
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        async with conn.transaction(isolation="read_committed"):
            # Serialize job creation for this session across orchestrator replicas.
            session_exists = await conn.fetchval(
                "SELECT TRUE FROM sessions WHERE id = $1 FOR NO KEY UPDATE",
                session_id,
            )
            if not session_exists:
                logger.warning("Ignoring JOB_READY for an unknown session")
                return

            await conn.execute(
                """
                INSERT INTO job_status (session_id, worker_type, status)
                SELECT $1, worker.type, 'PENDING'
                FROM unnest($2::text[]) AS worker(type)
                WHERE NOT EXISTS (
                    SELECT 1 FROM job_status
                    WHERE session_id = $1 AND worker_type = worker.type
                )
                """,
                session_id,
                list(workers),
            )


def job_ready_session_id(message: object) -> str | None:
    if not isinstance(message, dict):
        return None

    if "event_type" in message:
        event_type = message["event_type"]
        payload = message.get("payload")
    else:
        event_type = message.get("type")
        payload = message

    if event_type != "JOB_READY" or not isinstance(payload, dict):
        return None

    session_id = payload.get("session_id")
    return session_id if isinstance(session_id, str) and session_id.strip() else None


async def redis_listener():
    """
    Listens to Redis channel for JOB_READY events.
    """
    logger.info(f"Starting Redis listener on channel: {REDIS_CHANNEL}")
    try:
        r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
        pubsub = r.pubsub()
        await pubsub.subscribe(REDIS_CHANNEL)
        
        async for message in pubsub.listen():
            if message['type'] == 'message':
                try:
                    data = json.loads(message['data'])
                    session_id = job_ready_session_id(data)
                    if session_id is not None:
                        await create_jobs(session_id)

                except json.JSONDecodeError:
                    logger.error(f"Failed to decode message: {message['data']}")
                except Exception as e:
                    logger.error(f"Error processing message: {e}")
                    
    except Exception as e:
        logger.error(f"Redis listener error: {e}")
        # In a real app, we might want to restart the listener or exit the app to let Docker restart it.
        # For now, let's just log it.

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    task = asyncio.create_task(redis_listener())
    yield
    # Shutdown
    # Force cancel the task if needed, or let it die with the loop
    task.cancel()
    if db_pool:
        await db_pool.close()

app = FastAPI(lifespan=lifespan)

@app.get("/health")
async def health_check():
    return {"status": "ok"}
