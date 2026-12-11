import uuid
from fastapi import APIRouter, HTTPException, WebSocket
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.agent.fallback import http_fallback_registry
from app.core.database import AsyncSessionLocal
from app.services.voice_engine import VoiceSessionHandler, gemini_configured
from app.core.config import settings
from app.models.models import VoiceSession, SessionStatus

router = APIRouter()


class FallbackTurnRequest(BaseModel):
    text: str


@router.get("/status")
async def voice_status():
    return {"gemini_configured": gemini_configured(), "live_model": settings.GEMINI_LIVE_MODEL,
            "vertex": settings.GOOGLE_GENAI_USE_VERTEXAI}


@router.get("/live")
async def voice_live_http_upgrade_notice():
    """Explicit 426 when a proxy/client strips WebSocket Upgrade headers instead of returning 404."""
    return JSONResponse(
        status_code=426,
        content={
            "detail": "WebSocket upgrade required on /api/v1/voice/live; use /api/v1/voice/fallback/start over HTTPS."
        },
        headers={"Upgrade": "websocket"},
    )


@router.websocket("/live")
async def websocket_voice_live(websocket: WebSocket):
    await websocket.accept()
    session_id = str(uuid.uuid4())
    async with AsyncSessionLocal() as db:
        db.add(VoiceSession(id=session_id, language="multi", status=SessionStatus.ACTIVE.value))
        await db.commit()
    await VoiceSessionHandler(websocket=websocket, session_id=session_id).run()


@router.post("/fallback/start")
async def start_http_fallback():
    session = await http_fallback_registry.create(session_factory=AsyncSessionLocal)
    events = await session.start()
    return {"session_id": session.session_id, "events": events}


@router.post("/fallback/{session_id}/turn")
async def run_http_fallback_turn(session_id: str, body: FallbackTurnRequest):
    session = http_fallback_registry.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Fallback voice session not found or expired")
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="Text utterance cannot be empty")
    events = await session.handle_turn(body.text)
    return {"session_id": session_id, "events": events}


@router.get("/fallback/{session_id}/events")
async def poll_http_fallback_events(session_id: str):
    session = http_fallback_registry.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Fallback voice session not found or expired")
    events = await session.poll_events()
    return {"session_id": session_id, "events": events}


@router.post("/fallback/{session_id}/close")
async def close_http_fallback(session_id: str):
    await http_fallback_registry.remove(session_id)
    return {"closed": True}
