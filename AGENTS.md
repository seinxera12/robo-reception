# Project Agent Constitution

## 1. Source of Truth & Context Discipline
- **Code overrides prose.** If `.agents/state/` docs disagree with actual code, tests, or schemas, trust the code and flag the drift.
- **Read lean first:** At session start, read `.agents/state/CODEBASE_FACTS.md`, `.agents/state/ACTIVE_WORK.md`, and the top entry of `.agents/state/HANDOFF.md`. Do NOT scan the entire repository.
- **Plan before editing:** For any non-trivial change (more than 2 files, or schema/API/auth impact), run `/plan-feature` and wait for human approval before modifying code.

## 2. Stack & Verification Commands
- **Project & Stack:** Robo Reception Assistant (`reception-robo`) — Python 3.11 (`uv`), FastAPI + Uvicorn, PydanticAI (Groq), Faster-Whisper (STT), Kokoro (TTS), Silero VAD, PostgreSQL 16 + SQLAlchemy 2.0 + Alembic, Redis 7, Ntfy, vanilla HTML5/Web Audio frontend.
- **Verify Gate (mandatory before handoff):** `uv run --no-sync python .agents/scripts/verify_gate.py`
- **Fast Targeted Test:** `uv run --no-sync pytest <path>` (or `uv run --no-sync python -B test_logging_setup.py`)
- **State Sync Check (read-only on exit 0):** `uv run --no-sync python .agents/scripts/sync_check.py`
- **Anchor State Docs (after `/sync-state`):** `uv run --no-sync python .agents/scripts/sync_check.py --anchor`
- **Harness Integrity Check:** `uv run --no-sync python .agents/scripts/harness_lint.py`
- **Full Stack / Integration (excluded from fast verify gate):** `docker compose up -d --build` (or `make up`), `uv run --no-sync alembic upgrade head`, `uv run --no-sync python seed.py`.

## 3. Hard Architectural Invariants
- Never commit secrets, `.env` files, or unverified generated migrations.
- Formatting and lint rules are enforced deterministically by `uv run --no-sync python .agents/scripts/verify_gate.py`; do not reformat untouched files.
- Never claim tests or builds pass without running them and citing actual output.
- **PydanticAI tool registration order:** In `app/agent/core.py`, tool modules (`app/tools/*`) MUST be imported *after* `agent` is defined so `@agent.tool` decorators bind cleanly.
- **Redis Pub/Sub parser safety:** WebSocket/SSE pub/sub listeners MUST use the pure-Python `_AsyncRESP2Parser` (not `hiredis`) and `get_message()` polling to avoid dropped `robo:events` frames.
- **WebSocket send serialization:** All WebSocket writes in `app/voice/ws_handler.py` MUST funnel through the single `_send_queue` / `ws_writer` task (Starlette WebSockets are not concurrent-send-safe).
- **Alembic canonical path:** All schema migrations live in `app/db/migrations/versions/` (per `alembic.ini`), never `app/alembic/`.

## 4. Multi-Developer Coordination (`dev`)
- **Check locks before editing:** Inspect `origin/dev`, open PRs, and `.agents/state/ACTIVE_WORK.md`. Never modify paths locked by another developer without explicit human confirmation.
- **Serialized bottlenecks:** Coordinate edits sequentially on `dev` for `uv.lock`, `requirements.txt`, `app/db/models.py`, `app/db/migrations/versions/`, `app/config.py`, and `app/main.py`.
- **Two-step sync flow:** Commit feature code first, run `uv run --no-sync python .agents/scripts/sync_check.py`; if exit code is `2`, run `/sync-state` (which updates drifted docs and runs `uv run --no-sync python .agents/scripts/sync_check.py --anchor`), then commit state docs separately. Never run `git commit --amend` after anchoring.
- **Workflow Playbook:** See `.agents/DEV_WORKFLOW.md` for full lifecycle, manual escape hatches, and conflict rules.

## 5. Available Skills (`.agents/skills/*/SKILL.md`)
- `/plan-feature` — Verify path locks, read minimal context, and produce a file + test plan before editing.
- `/sync-state` — Reconcile drifted state docs against bounded diffs and run `uv run --no-sync python .agents/scripts/sync_check.py --anchor`.
- `/pr-handoff` — Run verification gates and generate an evidence-backed PR summary.
- `/db-migration` — Coordinate Alembic schema migrations in `app/db/migrations/versions/` and verify locally before shipping.
