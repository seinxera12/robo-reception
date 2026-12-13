---
last_synced_commit: 409db78e34707a1eb4e99042526fa5edba5f28bf
watched_paths:
  - app/
  - frontend/
  - docker-compose.yml
  - Makefile
  - main.py
---

# Verified Open Issues & Technical Debt

> Tracks verified, still-open bugs and risks with concrete `file:line` evidence. Remove an item only after verifying the fix in actual code and passing tests.

## Bugs & Functional Edge Cases
- **Already-checked-in visitors get "No appointment found":** `app/tools/appointments.py:63,102` filters strictly on `status = 'scheduled'`. If a visitor who already checked in asks about their appointment again (or during repeated manual testing with `APT001`), `lookup_appointment` returns `found=False` instead of reporting that they are already checked in.
- **Docker Compose internal service port mismatch:** `docker-compose.yml:62,64` sets `DATABASE_URL` to `postgres:5434` and `NTFY_HOST` to `ntfy:8081` for the `reception-api` container, whereas inside the Docker network Postgres listens on `5432` and Ntfy listens on `80` (`5434` and `8081` are host-mapped ports).

## Security & Reliability Gaps
- **No endpoint authentication:** `/ws/voice/{kiosk_id}`, `/chat/{kiosk_id}`, `/chat/{kiosk_id}/session`, `/chat/{kiosk_id}/events`, and `/acknowledge/{appointment_id}` accept unauthenticated requests (`app/main.py:129-133`, `app/voice/ws_handler.py:27-35`, `app/api/acknowledge.py:16-23`).
- **No rate limiting or metrics/monitoring:** `app/main.py:127-145` has no rate-limiting middleware or Prometheus/health metrics beyond `/health` and `/ping`.

## Testing & Tooling Debt
- **Limited automated test coverage:** `tests/test_wayfinding.py` covers wayfinding graph/SVG/tool/API unit tests (19 tests), but existing tools (`appointments.py`, `notifications.py`, `hosts.py`, `info.py`), session/WS/SSE handlers, and `tests/integration/` (`Makefile:19-20`) still lack automated tests.
- **No linter/typechecker configured:** `pyproject.toml:31-35` only lists `pytest` and `pytest-asyncio` in dev dependencies (no `ruff` or `mypy`/`pyright`).

## Cleanup & Technical Debt
- **Unused duplicate `app/alembic/` directory:** `alembic.ini:8` points to `app/db/migrations`, leaving `app/alembic/{env.py,README,script.py.mako}` unused.
- **Unused root `main.py`:** `main.py:1-6` is the default `uv init` hello-world stub (`app/main.py` is the real FastAPI entrypoint).
- **Hardcoded frontend `KIOSK_ID`:** `frontend/index.html:146` hardcodes `const KIOSK_ID = "kiosk-01"`.
- **Unused `ollama` container:** `docker-compose.yml:47-54` runs `ollama`, but `app/config.py` and `app/agent/core.py` only use Groq.
