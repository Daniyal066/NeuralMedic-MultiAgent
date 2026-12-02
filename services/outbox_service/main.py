import os
import time
import json
import psycopg2
from psycopg2.extras import RealDictCursor
import redis
import logging
from uuid import UUID

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("OutboxPoller")

# Configuration
DB_HOST = os.getenv("DB_HOST", "postgres")
DB_NAME = os.getenv("DB_NAME", "neuralmedic")
DB_USER = os.getenv("DB_USER", "admin")
DB_PASS = os.getenv("DB_PASS", "password123")
DB_PORT = os.getenv("DB_PORT", "5432")
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
POLL_INTERVAL = 2  # Seconds
JOB_READY_WORKERS = (
    "pathology_hunter", "biometric_analyst", "risk_calculator", "pharmacology_agent",
)

def connect_db():
    return psycopg2.connect(
        host=DB_HOST,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASS,
        port=DB_PORT
    )

def main():
    logger.info("Starting Outbox Poller...")
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)

    while True:
        conn = None
        try:
            conn = connect_db()
            # Use RealDictCursor for easier access to columns
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # Select unprocessed events with concurrency safety
                cur.execute("""
                    SELECT id, aggregate_id, event_type, payload 
                    FROM outbox_events 
                    WHERE processed = FALSE AND next_attempt_at <= NOW()
                    ORDER BY next_attempt_at, id
                    LIMIT 10
                    FOR UPDATE SKIP LOCKED
                """)
                events = cur.fetchall()

                if events:
                    logger.info(f"Found {len(events)} unprocessed events.")
                    for event in events:
                        event_id = event['id']
                        agg_id = event['aggregate_id']
                        event_type = event['event_type']
                        payload = event['payload']
                        
                        # Harmonize with Orchestrator (use job_queue channel)
                        # We include the standard payload plus the aggregate metadata
                        message = {
                            "event_id": str(event_id),
                            "aggregate_id": agg_id,
                            "event_type": event_type,
                            "payload": payload
                        }
                        
                        encoded_message = json.dumps(message)
                        if event_type == "JOB_READY":
                            session_id = payload.get("session_id") if isinstance(payload, dict) else None
                            try:
                                normalized_id = str(UUID(session_id)) if isinstance(session_id, str) else None
                            except ValueError:
                                normalized_id = None
                            cur.execute("""
                                SELECT COUNT(DISTINCT worker_type) AS jobs
                                FROM job_status
                                WHERE session_id = %s::uuid AND worker_type = ANY(%s)
                            """, (normalized_id, list(JOB_READY_WORKERS)))
                            if cur.fetchone()["jobs"] != len(JOB_READY_WORKERS):
                                r.publish("job_queue", encoded_message)
                                cur.execute("""
                                    UPDATE outbox_events
                                    SET next_attempt_at = NOW() + INTERVAL '5 seconds'
                                    WHERE id = %s
                                """, (event_id,))
                                continue
                        else:
                            r.publish("job_queue", encoded_message)
                        r.publish("healthcare_events", encoded_message)
                        
                        logger.info("Processed outbox event %s (%s)", event_id, event_type)

                        # Mark as processed
                        cur.execute("UPDATE outbox_events SET processed = TRUE WHERE id = %s", (event_id,))
                    
                    conn.commit()
            
        except Exception as e:
            logger.error(f"Error in poller: {e}")
            if conn:
                conn.rollback()
        finally:
            if conn:
                conn.close()
        
        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    main()
