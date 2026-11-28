# 🎙️ Vocal Vault — Bolo aur Likho

A voice-first, hands-free **udhaar (credit) + restock ledger** for Indian kirana shopkeepers.
You speak in Hinglish, it writes to **Neon PostgreSQL**, and it answers back in under 3 seconds.

> “Sharma ji ke 180 rupaye udhaar likh de, aur Amul butter aur Tata Namak khatam ho gaya.”
> → “Done. Sharma ji ka 180 rupaye jud gaya, total 640 baaki. Amul Butter aur Tata Namak restock list mein add ho gaye.”

```
vocal-vault/
├── backend/            FastAPI + psycopg2 (Neon PostgreSQL)
│   ├── app/
│   │   ├── main.py       REST endpoints
│   │   ├── service.py    intent resolution, atomic writes, undo/correct, summary, Hinglish replies
│   │   ├── nlu.py        LLM intent parser (Groq/OpenAI-compatible) + offline rule-based fallback
│   │   ├── numbers.py    Hindi number words → digits (dedh sau=150, dhai sau=250, pachas=50 …)
│   │   ├── translit.py   Devanagari → Roman (Web Speech hi-IN often returns Devanagari)
│   │   ├── matching.py   pg_trgm + ILIKE fuzzy customer matching, “Kaunse Ramesh?” logic
│   │   ├── db.py         Neon pool, atomic tx(), IST timezone, auto-seed
│   │   └── schema.sql    tables (auto-created on startup)
│   ├── tests/test_parser.py
│   └── .env.example    ← put your keys here
├── frontend/           React + Vite (mobile-first, single screen)
│   ├── src/voice/stt.js  Web Speech API  OR  mic + noise suppression + 1.5 s VAD → Whisper
│   ├── src/voice/tts.js  Hinglish TTS + earcons
│   └── .env.example    ← backend URL + voice settings
└── render.yaml         one-click backend deploy on Render
```

---

## 1. What you need to fill in (all placeholders)

| Where | Variable | What to put |
|---|---|---|
| `backend/.env` | `DATABASE_URL` | **Neon** connection string. Neon → Project → **Connect** → pick the **Pooled** string (host has `-pooler`), keep `?sslmode=require` |
| `backend/.env` | `LLM_API_KEY` | Groq API key (console.groq.com). *Optional* — without it the offline rule parser is used |
| `backend/.env` | `STT_API_KEY` | Only for Whisper mode. Falls back to `LLM_API_KEY` |
| `backend/.env` | `DISTRIBUTOR_PHONE` | Distributor WhatsApp, digits with country code, e.g. `919876543210` |
| `backend/.env` | `SHOP_NAME`, `CORS_ORIGINS` | Shop name used in WhatsApp messages; your frontend URL(s) |
| `frontend/.env` | `VITE_API_URL` | `http://localhost:8000` locally, or your Render URL |

Any OpenAI-compatible LLM works: change `LLM_BASE_URL` / `LLM_MODEL`.

## 2. Neon setup (2 minutes)

1. Create a project at neon.tech (pick the **Singapore / ap-southeast-1** region for India).
2. Copy the **pooled** connection string into `backend/.env` → `DATABASE_URL`.
3. That's it. On first start the backend runs `schema.sql` (enables `pg_trgm`, creates tables) and seeds demo data.
   You can also paste `backend/app/schema.sql` into Neon's SQL Editor manually.

Seed data: Sharma ji ₹460, Gupta ji ₹220, Verma ji ₹0, Ramesh Sharma ₹150, Ramesh Verma ₹90 (the two Rameshes are there for the ambiguity demo), plus the restock items Parle-G Biscuit and Fortune Oil.

## 3. Run locally

```bash
# backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # fill DATABASE_URL (+ LLM_API_KEY)
uvicorn app.main:app --reload --port 8000
python -m tests.test_parser                              # offline parser tests

# frontend (new terminal)
cd frontend
npm install
cp .env.example .env
npm run dev                                              # http://localhost:5173
```

**Phone testing:** the mic needs HTTPS (or localhost). Deploy the frontend, or open it through a tunnel (`ngrok http 5173`), and set `VITE_API_URL` to an HTTPS backend.

## 4. Deploy

- **Backend → Render:** New → Blueprint → select the repo (it uses `render.yaml`), then add `DATABASE_URL`, `LLM_API_KEY` and the rest in the env vars.
- **Frontend → Vercel:** import the repo with root dir `frontend` (Vite is auto-detected) and set `VITE_API_URL=https://<your-render-app>.onrender.com`.
- Set the backend's `CORS_ORIGINS` to your Vercel URL.

## 5. Voice flow (what to demo)

| Say | What happens |
|---|---|
| “Sharma ji ke 180 rupaye udhaar likh de, aur Amul butter aur Tata Namak khatam ho gaya” | credit +180 (460→640) **and** 2 restock items, in **one** atomic transaction |
| “Sharma ji ne 500 rupaye de diye” | payment → balance 140, green card |
| “180 nahi 280” / “Galat hai, 280 likho” | latest entry corrected, balance adjusted by the difference |
| “Galat hai” / “Undo” / big **Undo** button | the whole last command rolled back (credit + its restock items) |
| “Ramesh ke 100 likh do” | “Kaunse Ramesh? Sharma ya Verma?” → answer “Verma” or tap a name |
| “Gupta ji ka udhaar likh do” (no amount) | “Kitne rupaye likhun?” → mic reopens for 6 s |
| “Verma ji ka kitna baaki hai” | spoken balance |
| “Gupta ji ko reminder bhejo” | WhatsApp reminder opens with the amount filled in |
| “Aaj ka hisaab batao” / “Restock list sunao” | daily summary sheet + “Kya distributor ko WhatsApp bheju?” → “haan bhejo” |
| Mumbling / noise / confidence < 70 % | nothing written, “Shoor zyada hai, ek baar phir boliye”, mic reopens |
| New name (“Pappu bhai ke 60 likh do”) | opens a new khata automatically |

**Hands-free mode** (🎧 button): the mic loops and only acts on commands that start with **“Vocal Vault …”**, so customer chatter is ignored.
**Space bar** toggles the mic on desktop. The ⌨️ button lets you type commands for testing without a mic.

## 6. How noise, accents and mishearing are handled

- **STT modes** (`VITE_STT_MODE`):
  - `webspeech` uses the browser Speech API (free and fast; best on Chrome/Android) with interim transcript and a 1.5 s silence cutoff.
  - `whisper` records with browser `noiseSuppression` / `echoCancellation` / `autoGainControl` and a 120 Hz high-pass filter (cuts fan hum). An energy-based VAD with noise-floor calibration stops after 1.5 s of silence, then Groq Whisper transcribes it. Confidence comes from Whisper's `avg_logprob` and `no_speech_prob`.
  - `auto` picks Web Speech when available and otherwise Whisper.
- **Confidence gate:** if STT confidence is below `CONFIDENCE_THRESHOLD` (0.7), or the LLM is unsure, nothing touches the DB.
- **Hinglish normalisation:** Devanagari is transliterated, number words become digits (`dedh sau`, `dhai sau`, `saade teen sau`, `do sau pachas`, `ek hazaar do sau`, `₹1,200`, `2k`), and the wake phrase is stripped.
- **Name matching:** honorifics (ji, bhai, sahab, uncle…) are stripped, an exact match wins, then pg_trgm `similarity` / `word_similarity` + `ILIKE`. When several names are close, the app asks. Follow-up answers are matched phonetically (वर्मा ≈ Verma).
- **Atomicity:** every voice command is one PostgreSQL transaction. All intents are resolved first; if anything needs a question, **nothing** is written until it's answered.

## 7. API

| Method | Path | Body / notes |
|---|---|---|
| POST | `/api/voice-command` | `{transcript, confidence?, pending?}` → `{status, speech, card, results, pending, action, command_id, listen_again, listen_timeout_ms}`. Send `pending` back with the next utterance for follow-ups. |
| GET | `/api/ledger` | customers, last 40 transactions, restock items |
| POST | `/api/undo` | `{command_id?}`. Without an id it undoes the latest command |
| GET | `/api/summary` | today's credit/payment totals, outstanding, restock list, WhatsApp links |
| POST | `/api/transcribe` | multipart `audio` → `{text, confidence}` (Whisper) |
| POST | `/api/restock/mark-ordered` | `{ids?: number[]}`. With no ids it marks every item |
| PATCH | `/api/customers/{id}` | `{phone}` |
| GET | `/api/health` | shows which keys are configured |

Schema extras beyond the brief: a `voice_commands` table plus a `command_id` column on `transactions` and `restock_items`, so one Undo removes everything a single sentence created.

## 8. Notes / next steps

- TTS uses the browser voice (`en-IN` reads Roman Hinglish most naturally; change it with `VITE_TTS_LANGS`). For a more natural voice, plug in a cloud TTS (Google `hi-IN` Neural, Azure `hi-IN-SwaraNeural`, ElevenLabs) behind a `/api/tts` endpoint.
- Single-shop prototype: there is no auth yet. Add a `shops` table + `shop_id` on every table for multi-tenant use.
- WhatsApp uses `wa.me` deep links (no API key). For automatic sending, swap in the WhatsApp Business Cloud API.
