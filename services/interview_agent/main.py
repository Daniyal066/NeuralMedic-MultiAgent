import json
import logging
import os
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException
from groq import Groq
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

import models
from database import get_db

app = FastAPI(title="Interview Agent")
logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """Gather the patient's reported symptoms, duration, severity, and medical history.
Ask one or two follow-up questions at a time. Do not diagnose or recommend treatment.
When intake is complete, end the response with a JSON object in this format:
{"status":"complete","symptoms_extracted":"reported symptoms","medical_history_extracted":"reported history"}
Until then, omit the JSON object."""


class ChatMessage(BaseModel):
    patient_id: str = Field(min_length=1, max_length=50)
    message: str = Field(min_length=1, max_length=4000)


class ChatResponse(BaseModel):
    reply: str
    status: str


class FollowUp(BaseModel):
    patient_id: str = Field(min_length=1, max_length=50)
    vital_signs: str = Field(default="", max_length=400)
    medications: str = Field(default="", max_length=400)
    allergies: str = Field(default="", max_length=400)


def interview_reply(history: list[dict[str, str]]) -> str:
    if os.getenv("INTAKE_MODE", "synthetic") == "synthetic":
        answers = [item["content"] for item in history if item["role"] == "user"]
        if len(answers) == 1:
            return "When did the symptoms start, and what medical history should the reviewer know?"
        return "The intake has been recorded.\n" + json.dumps({
            "status": "complete",
            "symptoms_extracted": answers[0],
            "medical_history_extracted": answers[-1],
        })

    try:
        reply = Groq(timeout=20).chat.completions.create(
            messages=history,
            model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            temperature=0.3,
        ).choices[0].message.content
    except Exception as error:
        logger.warning("Interview model request failed (%s)", type(error).__name__)
        raise HTTPException(status_code=502, detail="Interview model unavailable") from error
    if not reply:
        raise HTTPException(status_code=502, detail="Interview model returned an empty reply")
    return reply


@app.post("/chat/{session_id}", response_model=ChatResponse)
def handle_chat(session_id: UUID, payload: ChatMessage, db: Session = Depends(get_db)):
    key = str(session_id)
    query = db.query(models.Healthcare).filter_by(session_id=key)
    record = query.first()
    if record and record.patient_id != payload.patient_id:
        raise HTTPException(status_code=404, detail="Session not found")
    if record and record.symptoms_text is not None:
        raise HTTPException(status_code=409, detail="Intake already completed")

    original = record.transcript if record else None
    db.rollback()
    history = json.loads(original) if original else [{"role": "system", "content": SYSTEM_PROMPT}]
    history.append({"role": "user", "content": payload.message})
    reply = interview_reply(history)
    candidate = reply.strip().removesuffix("```").rstrip()
    extracted = None
    body = reply
    for index, character in enumerate(candidate):
        if character != "{":
            continue
        try:
            extracted = json.loads(candidate[index:])
        except json.JSONDecodeError:
            continue
        body = candidate[:index].rstrip()
        break
    complete = (
        isinstance(extracted, dict)
        and extracted.get("status") == "complete"
        and isinstance(extracted.get("symptoms_extracted"), str)
        and isinstance(extracted.get("medical_history_extracted"), str)
    )
    if complete:
        reply = body.removesuffix("```json").strip() or "The intake has been recorded."
    history.append({"role": "assistant", "content": reply})

    db.execute(text("""
        INSERT INTO sessions (id, patient_id) VALUES (:id, :patient)
        ON CONFLICT (id) DO NOTHING
    """), {"id": session_id, "patient": payload.patient_id})
    owner = db.execute(text("""
        SELECT patient_id FROM sessions WHERE id = :id FOR NO KEY UPDATE
    """), {"id": session_id}).scalar_one()
    if owner != payload.patient_id:
        raise HTTPException(status_code=404, detail="Session not found")

    record = query.populate_existing().first()
    if (record.transcript if record else None) != original:
        raise HTTPException(status_code=409, detail="Another reply was saved. Please retry.")
    if not record:
        record = models.Healthcare(patient_id=payload.patient_id, session_id=key)
        db.add(record)
    record.transcript = json.dumps(history)
    if complete:
        record.symptoms_text = extracted["symptoms_extracted"]
        record.medical_history = extracted["medical_history_extracted"]
        db.execute(text("""
            INSERT INTO outbox_events (aggregate_id, event_type, payload)
            SELECT :session, 'JOB_READY', jsonb_build_object('session_id', CAST(:session AS text))
            WHERE NOT EXISTS (
                SELECT 1 FROM outbox_events
                WHERE aggregate_id = :session AND event_type = 'JOB_READY'
            )
        """), {"session": key})
    db.commit()
    return ChatResponse(reply=reply, status="complete" if complete else "ongoing")


@app.post("/chat/{session_id}/follow-up", response_model=ChatResponse)
def save_follow_up(session_id: UUID, payload: FollowUp, db: Session = Depends(get_db)):
    if os.getenv("INTAKE_MODE", "synthetic") != "synthetic":
        raise HTTPException(status_code=404, detail="Synthetic follow-up is unavailable")
    inputs = {
        name: value.strip() for name, value in {
            "measured vital signs": payload.vital_signs,
            "medication list": payload.medications,
            "allergy list": payload.allergies,
        }.items() if value.strip()
    }
    if not inputs:
        raise HTTPException(status_code=422, detail="Provide at least one follow-up field")

    owner = db.execute(text("""
        SELECT patient_id FROM sessions WHERE id = :id FOR NO KEY UPDATE
    """), {"id": session_id}).scalar_one_or_none()
    if owner != payload.patient_id:
        raise HTTPException(status_code=404, detail="Session not found")

    record = db.query(models.Healthcare).filter_by(session_id=str(session_id)).one_or_none()
    if record is None or record.symptoms_text is None:
        raise HTTPException(status_code=409, detail="Complete the interview first")

    # Wait for in-flight checks before replacing their inputs and results.
    db.execute(text("""
        UPDATE job_status SET status = 'PENDING' WHERE session_id = :id
    """), {"id": session_id})
    db.execute(text("""
        DELETE FROM reasoning_paths
        WHERE job_id IN (SELECT job_id FROM job_status WHERE session_id = :id)
    """), {"id": session_id})
    record.follow_up_inputs = {**record.follow_up_inputs, **inputs}
    history = json.loads(record.transcript)
    reply = "Your follow-up was saved and the checks will refresh."
    history.extend([
        {"role": "user", "content": "\n".join(f"{key}: {value}" for key, value in inputs.items())},
        {"role": "assistant", "content": reply},
    ])
    record.transcript = json.dumps(history)
    db.commit()
    return ChatResponse(reply=reply, status="complete")
