---
last_synced_commit: b9285a86912b9c4ba5604a8ba849a0fd9484773f
watched_paths:
  - app/main.py
  - app/config.py
  - app/agent/
  - app/api/
  - app/chat/
  - app/db/
  - app/session/
  - app/tools/
  - app/voice/
  - frontend/
  - alembic.ini
  - pyproject.toml
  - docker-compose.yml
---

# System Architecture — Robo Reception Assistant (`reception-robo`)

> High-level design invariants and boundaries. Machine-generated file maps live in `.agents/state/CODEBASE_FACTS.md`.

## 1. Core Components & Boundaries
- **Application Entrypoint (`app/main.py`):** FastAPI app with `lifespan` hook that runs `alembic upgrade head` in a worker thread, connects Redis (`app.state.redis`), pre-warms Faster-Whisper STT (`app.state.stt_model`) and Kokoro TTS, imports `app.agent.core` to register tools, mounts routers (`health`, `acknowledge`, `wayfinding`, `ws`, `tts`, `chat`), and serves `frontend/` at `/static`.
- **Voice Pipeline (`app/voice/`):**
  - `ws_handler.py`: WebSocket `/ws/voice/{kiosk_id}` (optional `?session_uuid=`). Runs 3 concurrent tasks: `ws_writer` (serialized `_send_queue`), `redis_listener` (pure-Python `_AsyncRESP2Parser` polling `robo:events` and forwarding `checkin_complete`, `notification_sent`, `host_acknowledged`, and `wayfinding`), and `audio_loop` (Silero VAD -> Faster-Whisper STT -> `run_agent()` -> `synthesise_stream()` Kokoro TTS).
  - `vad.py`, `stt.py`, `tts.py`, `tts_handler.py`: Audio segmentation, transcription, sentence-streaming synthesis, and HTTP TTS endpoint.
- **Text Chat & SSE Pipeline (`app/chat/http_handler.py`):**
  - `POST /chat/{kiosk_id}/session` creates a shared `session_uuid` reused by both HTTP chat and voice WebSocket.
  - `POST /chat/{kiosk_id}` runs `run_agent()` against the same Redis session and persists PydanticAI message history.
  - `GET /chat/{kiosk_id}/events?session_uuid=...` streams `robo:events` via SSE for browser badge updates.
- **LLM Agent & Tools (`app/agent/`, `app/tools/`):**
  - `app/agent/core.py`: PydanticAI `Agent` backed by Groq (`meta-llama/llama-4-scout-17b-16e-instruct`), `deps_type=RoboDeps`, `retries=2`. Tools are registered via `_register_tools()` *after* `agent` instantiation.
  - `app/agent/prompts.py`: Dynamic system prompt builder injecting current timestamp and `checkin_stage`.
  - `app/tools/appointments.py`: `lookup_appointment` (exact code or `pg_trgm` fuzzy match `> 0.3`, confident `>= 0.45`, filters `status = 'scheduled'`), `check_availability`, `confirm_appointment`, `update_checkin_status` (publishes `checkin_complete`).
  - `app/tools/notifications.py`: `notify_host` (posts push notification to Ntfy with `/acknowledge/{appointment_id}?session_uuid=...` action link, sets `notification_sent`, publishes `notification_sent`).
  - `app/tools/hosts.py`, `app/tools/info.py`: Active host listing and reception info lookup.
  - `app/wayfinding/graph.py`, `app/tools/wayfinding.py`: NetworkX shortest-path routing (`compute_directions`) over `data/building_graph.json` (20 nodes, 20 edges, room aliases) and `get_directions` tool publishing `session_uuid`-scoped `wayfinding` events to `robo:events`.
- **Acknowledgement, Wayfinding & Health APIs (`app/api/`):**
  - `acknowledge.py`: `GET /acknowledge/{appointment_id}` idempotently sets `notification_acknowledged = True`, publishes `host_acknowledged` to `robo:events`, and returns a mobile-friendly HTML confirmation card.
  - `wayfinding.py`: `GET /wayfinding/floor-plan/{floor}` serves `data/floor_plan_f{1,2}.svg` (`image/svg+xml`) for floors 1 and 2 (`404` otherwise).
  - `health.py`: `/health` and `/ping` liveness/readiness checks.
- **Frontend (`frontend/index.html`, `frontend/worklet.js`):** Single-page kiosk client using `AudioWorklet` (16kHz Int16 PCM capture), Web Audio playback, HTTP chat, SSE + WebSocket `ui_update` listeners for check-in status badges.

## 2. Data & Persistence Model
- **PostgreSQL 16 + SQLAlchemy 2.0 Async (`app/db/models.py`, `app/db/session.py`):**
  - `hosts`: `id` (UUID), `name`, `email` (unique), `department`, `notification_channel` (Ntfy topic), `is_active`.
  - `appointments`: `id` (UUID), `appointment_code` (unique), `visitor_name`, `host_id` (FK), `room`, `floor`, `scheduled_at` (tz-aware), `status` (`scheduled` | `checked_in` | `cancelled`), `check_in_at`, `notification_sent`, `notification_acknowledged`.
  - `availability_slots`: `id` (UUID), `host_id` (FK), `slot_start` (tz-aware), `slot_end` (tz-aware), `is_booked`.
  - Requires `pg_trgm` extension (enabled in migration `5a0572bb674c_enable_pg_trgm.py`).
- **Migrations (`alembic.ini` -> `app/db/migrations/versions/`):** Managed via Alembic; auto-upgraded to `head` during FastAPI `lifespan` startup.
- **Redis 7 (`app/session/manager.py`):**
  - Keys `session:{kiosk_id}:{session_uuid}` with 30-minute TTL (`SESSION_TTL = 1800`), updated with optimistic locking (`WATCH`/`MULTI`, 3 retries). Stores `visitor_name`, `current_appointment_id`, `host_id`, `checkin_stage`, and serialized `conversation_history`.
  - Pub/Sub channel `robo:events` carries JSON events (`checkin_complete`, `notification_sent`, `host_acknowledged`, `wayfinding`) scoped by `session_uuid`.

## 3. Auth, Security & Domain Invariants
- **No Auth / Rate Limiting Yet:** Endpoints (`/ws/voice/{kiosk_id}`, `/chat/{kiosk_id}`, `/acknowledge/{appointment_id}`) currently have no authentication or rate limiting (tracked in `.agents/state/OPEN_ISSUES.md`).
- **Configuration (`app/config.py`):** Pydantic `BaseSettings` reading `.env` (never committed). Required secret: `GROQ_API_KEY`.
- **Logging (`app/logging_config.py`):** Configured at the top of `app/main.py` before other imports; suppresses third-party library noise (`torch`, `sqlalchemy`, etc.) to `WARNING+`.

## 4. External Integrations & Contracts
- **Groq API (via `pydantic-ai[groq]`):** LLM inference for tool-calling dialogue (`GROQ_API_KEY`).
- **Ntfy (`NTFY_HOST`, `config/ntfy/server.yml`):** Push notification delivery to host topics (`{ntfy_host}/{host.notification_channel}`) with callback action URL `{base_url}/acknowledge/{appointment_id}?session_uuid={session_uuid}`.
- **Docker Compose (`docker-compose.yml`):** Orchestrates `postgres` (host `5434` -> container `5432`), `redis` (`6379`), `ntfy` (host `8081` -> container `80`), `ollama` (`11434`, currently unused), and `reception-api` (`8000`).
