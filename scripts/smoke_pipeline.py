import asyncio
import json
import os
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4

import asyncpg


def load_json(opener, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = Request("http://web:3000" + path, data=data, headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=30) as reply:
        return json.load(reply)


async def verify():
    anonymous = build_opener()
    for endpoint in ("/api/tasks", "/api/sessions"):
        try:
            load_json(anonymous, endpoint)
        except HTTPError as error:
            assert error.code == 401, error
        else:
            raise AssertionError(f"{endpoint} allowed an unauthenticated request")

    signed_in = build_opener(HTTPCookieProcessor(CookieJar()))
    load_json(signed_in, "/api/auth/login", {
        "username": os.getenv("SMOKE_ADMIN_USERNAME", "admin"),
        "password": os.getenv("SMOKE_ADMIN_PASSWORD", "admin123"),
    })

    session = uuid4()
    patient = "demo-" + session.hex
    db = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        for message, expected in [("Fictional fatigue", "ongoing"), ("Fictional history", "complete")]:
            reply = load_json(anonymous, "/api/intake", {"sessionId": str(session), "patientId": patient, "message": message})
            assert reply["status"] == expected, reply
        for _ in range(20):
            rows = await db.fetch("""
                SELECT job.worker_type, job.status, result.reasoning_jsonb
                FROM job_status job JOIN reasoning_paths result USING (job_id)
                WHERE job.session_id=$1
            """, session)
            if len(rows) >= 4:
                break
            await asyncio.sleep(1)
        assert len(rows) == 4 and all(row["status"] == "DONE" for row in rows), rows
        findings = {row["worker_type"]: json.loads(row["reasoning_jsonb"]) for row in rows}
        assert findings["biometric_analyst"]["missing_inputs"] == ["measured vital signs"], findings
        assert findings["pathology_hunter"]["available_inputs"] == ["reported symptoms"], findings
        feed = load_json(signed_in, "/api/tasks")
        assert len([task for task in feed["tasks"] if task["patientId"] == patient and task["status"] == "COMPLETED"]) == 4
        inspector = load_json(signed_in, "/api/sessions")
        saved = next(row for row in inspector["sessions"] if row["sessionId"] == str(session))
        assert len(saved["transcript"]) == 4, saved
        assert saved["review"]["status"] == "FOLLOW_UP_NEEDED", saved
        assert len(saved["review"]["findings"]) == 4, saved
        assert "measured vital signs" in saved["review"]["missingInputs"], saved
        load_json(anonymous, "/api/intake", {
            "sessionId": str(session), "patientId": patient, "kind": "follow-up",
            "followUp": {"vital_signs": "Fictional measurements", "medications": "None reported", "allergies": "None reported"},
        })
        for _ in range(20):
            intake = load_json(signed_in, "/api/sessions")
            saved = next(row for row in intake["sessions"] if row["sessionId"] == str(session))
            if saved["review"]["status"] == "READY_FOR_REVIEW":
                break
            await asyncio.sleep(1)
        assert saved["review"]["status"] == "READY_FOR_REVIEW", saved
        assert len(saved["transcript"]) == 6 and len(saved["review"]["findings"]) == 4, saved
        assert saved["review"]["missingInputs"] == [], saved
        assert await db.fetchval("SELECT count(*) FROM job_status WHERE session_id=$1", session) == 4
        print("Follow-up refreshed the same four jobs and moved the case to ready for review")
        for _ in range(15):
            if await db.fetchval("SELECT processed FROM outbox_events WHERE aggregate_id=$1 AND event_type='JOB_READY'", str(session)):
                break
            await asyncio.sleep(1)
        else:
            raise AssertionError("Outbox did not acknowledge persisted jobs")
        load_json(signed_in, "/api/auth/logout", {})
        try:
            load_json(signed_in, "/api/sessions")
        except HTTPError as error:
            assert error.code == 401, error
        else:
            raise AssertionError("The admin session was still active after logout")
        print("Intake, four persisted findings, dashboard, outbox acknowledgement, and admin access verified")
    finally:
        await db.execute("DELETE FROM reasoning_paths WHERE job_id IN (SELECT job_id FROM job_status WHERE session_id=$1)", session)
        await db.execute("DELETE FROM outbox_events WHERE aggregate_id=$1", str(session))
        await db.execute("DELETE FROM job_status WHERE session_id=$1", session)
        await db.execute("DELETE FROM healthcare WHERE session_id=$1", str(session))
        await db.execute("DELETE FROM sessions WHERE id=$1", session)
        await db.close()


if __name__ == "__main__":
    asyncio.run(verify())
