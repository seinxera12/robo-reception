---
last_synced_commit: 409db78e34707a1eb4e99042526fa5edba5f28bf
watched_paths:
  - AGENTS.md
  - CLAUDE.md
  - .agents/harness.json
  - .agents/scripts/
  - .agents/skills/
  - .claude/commands/
---

# Developer & Agent Workflow Playbook — Robo Reception Assistant (`reception-robo`)

> This guide self-syncs: whenever any file in `AGENTS.md`, `CLAUDE.md`, `.agents/harness.json`, `.agents/scripts/`, `.agents/skills/`, or `.claude/commands/` changes, `uv run --no-sync python .agents/scripts/sync_check.py` flags this file for update.

## 1. Operating Model
- **Humans** own intent, architectural tradeoffs, task division, and final PR review.
- **Scripts (`.agents/scripts/`)** own codebase facts, drift detection, fast verification, and harness linting (0 LLM tokens).
- **Agents (Antigravity / Claude Code)** own bounded planning, implementation, and targeted doc reconciliation.

## 2. Standard Task Lifecycle (`feat/*` -> `dev`)
1. **Pull & Check Drift:** `git pull origin dev` then `uv run --no-sync python .agents/scripts/sync_check.py`.
   - Exit `0` is strictly read-only (`git status` stays clean).
   - Exit `2` means watched code changed without syncing—run `/sync-state` before starting new work.
2. **Branch & Claim:** Branch off `dev`. Check `origin/dev` and open PRs, claim target paths in `.agents/state/ACTIVE_WORK.md` with an Issue/Draft PR link, and coordinate serialized bottlenecks sequentially.
3. **Plan First:** Open a fresh session and run `/plan-feature`. Approve the file + test plan before code is edited.
4. **Build in Small Slices:** Target exact `@file` paths from `.agents/state/CODEBASE_FACTS.md` and run fast targeted tests (`uv run --no-sync pytest <path>`) after each slice.
5. **Two-Step Verify & Anchor (Never `--amend`):**
   - Run `uv run --no-sync python .agents/scripts/verify_gate.py`, then commit your feature code (**Commit 1**).
   - Run `uv run --no-sync python .agents/scripts/sync_check.py`. If exit `0`, you are done. If exit `2`, run `/sync-state` (which runs `uv run --no-sync python .agents/scripts/sync_check.py --anchor`), then commit ONLY the updated `.agents/state/` docs (**Commit 2**).
6. **PR & Merge Commit:** Run `/pr-handoff` and open the PR. Merge into `dev` with a standard **Merge commit** (avoid Squash & Merge or Rebase & Merge so `last_synced_commit` SHAs remain valid in Git history), then remove your lock row from `.agents/state/ACTIVE_WORK.md`.

## 3. Command & Skill Decision Matrix

| Situation | Run This | Do NOT Run |
| :--- | :--- | :--- |
| Pulled merge from `dev` | `uv run --no-sync python .agents/scripts/sync_check.py` | `/sync-state` when exit code is `0` |
| Tiny 1-line fix or typo | Edit manually + `uv run --no-sync pytest <path>` | `/plan-feature` or `/sync-state` |
| Mid-feature WIP checkpoint | `uv run --no-sync pytest <path>` | `/pr-handoff` |
| Multi-file feature / refactor | Claim lock -> `/plan-feature` -> `uv run --no-sync python .agents/scripts/verify_gate.py` -> `uv run --no-sync python .agents/scripts/sync_check.py` | Unplanned repo-wide prompts |
| Harness / rule / script edit | `uv run --no-sync python .agents/scripts/harness_lint.py` -> `uv run --no-sync python .agents/scripts/sync_check.py` -> `/sync-state` | Silent edits leaving this guide stale |

## 4. Manual Coding & Hybrid Escape Hatch
- **No agent required:** Write code manually, run `uv run --no-sync python .agents/scripts/verify_gate.py`, and commit. Run `uv run --no-sync python .agents/scripts/sync_check.py`:
  - Exit `0`: push immediately.
  - Exit `2`: either run `/sync-state`, or manually add a 4-bullet summary to `.agents/state/HANDOFF.md`, run `uv run --no-sync python .agents/scripts/sync_check.py --anchor`, and commit the docs.
- **Manual edits mid-session:** Tell an active agent explicitly (`"I manually edited <path> to fix X; re-read it before continuing"`) or start a fresh session so it does not overwrite your edits from stale memory.

## 5. Session Hygiene & Pro Token Discipline
- **One task = one fresh session:** Close or reset long chats (20+ turns) after a clean WIP commit + handoff note.
- **Two-strike rule:** If an agent fails to fix the same error twice, stop arguing. Inspect the stack trace manually and start a fresh session with the exact file and error.
- **Rate-limit fallback:** Scripts are 100% local and deterministic; keep coding with `uv run --no-sync python .agents/scripts/verify_gate.py` and sync once quota resets.

## 6. Cross-Tool Parity & CI
- Antigravity reads `AGENTS.md` and `.agents/skills/*/SKILL.md` directly.
- Claude Code reads `CLAUDE.md` (`@AGENTS.md`) and `.claude/commands/` shims pointing to `.agents/skills/*/SKILL.md`.
- Keep all state docs tool-agnostic (file paths, symbols, commit SHAs only).
- No CI workflow is configured yet; when adding GitHub Actions, include a non-blocking PR drift check (`fetch-depth: 0`, `FAIL_ON_DRIFT: "false"`).

## 7. Merge Conflict & Unsticking Cheat Sheet
- **Conflict in `.agents/state/CODEBASE_FACTS.md`:** Accept either side, then run `uv run --no-sync python .agents/scripts/repo_snapshot.py`.
- **Conflict in `.agents/state/HANDOFF.md`:** Keep both entries chronologically (cap at 5; older entries stay in `git log -p .agents/state/HANDOFF.md`).
- **Conflict in `.agents/state/ACTIVE_WORK.md`:** Keep both rows; sync with your teammate if locked paths overlap.
- **`ORPHANED SHA` (e.g., after an accidental squash/rebase):** Run `/sync-state` (or `uv run --no-sync python .agents/scripts/sync_check.py --anchor` after confirming docs match code) and commit the anchored docs.
- **Local scratch archives:** `.agents/state/archive/` is gitignored for local-only historical notes; never commit superseded audits.

## 8. Environment Troubleshooting
- **Missing `.venv`:** Run `uv sync` to provision Python 3.11 and dependencies without touching `uv.lock`.
- **Windows without `make`:** Use `uv run --no-sync python .agents/scripts/...` directly (Makefile `agent-*` targets wrap the same commands for macOS/Linux/Git Bash).
- **Avoid `uv.lock` churn:** Always pass `--no-sync` when invoking harness scripts via `uv run` so local checks never mutate lockfiles.

## 9. Evolving the Harness
- **Linter before prompt:** Prefer enforcing new style/safety rules inside `uv run --no-sync python .agents/scripts/verify_gate.py` over adding prompt text.
- **Strict budgets:** Keep `AGENTS.md` under 150 lines, `CODEBASE_FACTS.md` under 200 lines, and `ARCHITECTURE.md` under 180 lines (verified by `uv run --no-sync python .agents/scripts/harness_lint.py`).
- **New reusable procedure:** Add `.agents/skills/<name>/SKILL.md` plus its matching `.claude/commands/<name>.md` shim, then run `uv run --no-sync python .agents/scripts/harness_lint.py`.
