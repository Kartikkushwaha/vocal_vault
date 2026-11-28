import logging
import math
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import service
from .config import settings
from .db import DatabaseNotConfigured, init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("vocalvault")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        init_db()
    except DatabaseNotConfigured as e:
        log.error("%s", e)
    except Exception as e:
        log.exception("Database init failed: %s", e)
    yield


app = FastAPI(title="Vocal Vault API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DatabaseNotConfigured)
async def _db_missing(_: Request, exc: DatabaseNotConfigured):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


# ---------------------------------------------------------------- models ---
class VoiceCommand(BaseModel):
    transcript: str
    confidence: float | None = None   # 0-1 from STT; null/0 = unknown (Web Speech on Android often reports 0)
    pending: dict | None = None       # echo back the "pending" object from the previous reply


class UndoRequest(BaseModel):
    command_id: int | None = None


class MarkOrdered(BaseModel):
    ids: list[int] | None = None      # null = mark every pending item as ordered


class PhoneUpdate(BaseModel):
    phone: str | None = None


# -------------------------------------------------------------- endpoints --
@app.get("/api/health")
def health():
    return {
        "ok": True,
        "database_configured": bool(settings.DATABASE_URL),
        "llm_configured": bool(settings.LLM_API_KEY),
        "stt_configured": bool(settings.STT_API_KEY),
    }


@app.post("/api/voice-command")
def voice_command(body: VoiceCommand):
    return service.process_command(body.transcript, body.confidence, body.pending)


@app.get("/api/ledger")
def ledger():
    return service.get_ledger()


@app.post("/api/undo")
def undo(body: UndoRequest | None = None):
    return service.do_undo(body.command_id if body else None)


@app.get("/api/summary")
def summary():
    return service.get_summary()


@app.post("/api/restock/mark-ordered")
def restock_mark_ordered(body: MarkOrdered):
    return {"updated": service.mark_ordered(body.ids)}


@app.patch("/api/customers/{customer_id}")
def customer_phone(customer_id: int, body: PhoneUpdate):
    c = service.update_customer_phone(customer_id, body.phone)
    if not c:
        raise HTTPException(404, "Customer not found")
    return c


@app.post("/api/transcribe")
async def transcribe(audio: UploadFile = File(...)):
    """Whisper STT (Groq by default). Used when the browser has no Web Speech API
    or VITE_STT_MODE=whisper. Returns text + a 0-1 confidence estimate."""
    if not settings.STT_API_KEY:
        raise HTTPException(503, "STT_API_KEY is not set in backend/.env")
    import httpx

    data = await audio.read()
    if len(data) < 1500:
        return {"text": "", "confidence": 0.0}
    prompt = ("Hinglish kirana dukaan: Sharma ji ke 180 rupaye udhaar likh do, Gupta ji ne 500 jama kiye, "
              "Amul butter, Tata namak, Parle-G khatam ho gaya, aaj ka hisaab batao, dedh sau, dhai sau.")
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            f"{settings.STT_BASE_URL.rstrip('/')}/audio/transcriptions",
            headers={"Authorization": f"Bearer {settings.STT_API_KEY}"},
            files={"file": (audio.filename or "speech.webm", data, audio.content_type or "audio/webm")},
            data={"model": settings.STT_MODEL, "response_format": "verbose_json", "temperature": "0", "prompt": prompt},
        )
    if r.status_code >= 400:
        log.warning("STT error %s: %s", r.status_code, r.text[:300])
        raise HTTPException(502, "Speech-to-text failed")
    j = r.json()
    segs = j.get("segments") or []
    if segs:
        avg_lp = sum(s.get("avg_logprob", -1) for s in segs) / len(segs)
        no_speech = max(s.get("no_speech_prob", 0) for s in segs)
        conf = math.exp(avg_lp) * (1 - (no_speech if no_speech > 0.5 else 0))
    else:
        conf = 0.9 if (j.get("text") or "").strip() else 0.0
    return {"text": (j.get("text") or "").strip(), "confidence": round(max(0.0, min(1.0, conf)), 3)}
