# Active Work & Path Locks

> **Shared Visibility Rule:** Editing this file on an unpushed local branch does NOT protect teammates from collisions. Always check `origin/dev` and open PRs first, push your branch or open a Draft PR/Issue immediately after claiming, and remove your row once merged.

## Active Claims

| Task / Issue / PR | Developer | Branch | Locked Paths / Resources | Status |
| :--- | :--- | :--- | :--- | :--- |
| *(none active)* | — | — | — | — |

## Serialized Bottlenecks (Coordinate Sequentially on `dev`)
- `uv.lock`, `requirements.txt`, `pyproject.toml` (dependency resolution)
- `app/db/models.py` & `app/db/migrations/versions/` (Alembic schema history)
- `app/config.py` & `app/main.py` (global settings, startup lifespan, router wiring)
