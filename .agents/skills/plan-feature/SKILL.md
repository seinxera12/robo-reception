---
name: plan-feature
description: Verify multi-developer path locks, inspect minimal codebase state, and draft a concise file-level and test-level implementation plan for human approval before modifying code.
---

# Plan Feature

Follow these steps strictly before editing any application code:

1. **Check Active Locks & Serialized Files:**
   - Read `.agents/state/ACTIVE_WORK.md` and check `AGENTS.md` for serialized bottlenecks.
   - Remind the developer to verify `origin/dev` and open PRs if the target touches shared modules or migrations.
   - If any target path is locked by another developer, STOP and ask the human before planning edits to that path.
2. **Load Lean Context Only:**
   - Read `.agents/state/CODEBASE_FACTS.md` and the top entry of `.agents/state/HANDOFF.md`.
   - Read `.agents/state/ARCHITECTURE.md` or `.agents/state/OPEN_ISSUES.md` ONLY if relevant to the requested task.
   - Inspect ONLY the specific target source/test files needed (do NOT scan the entire repository or spawn parallel sub-agents).
3. **Draft a Compact Plan:**
   - **Goal & Non-Goals:** 2–3 bullets defining exact scope.
   - **Target Files:** Exact paths to create or modify (and confirm no lock collisions).
   - **Data / Contract / Migration Impact:** Note any schema, API, or env var changes (flag `/db-migration` if a migration is needed).
   - **Verification Plan:** Exact targeted test command (`uv run --no-sync pytest <path>`) and final gate (`uv run --no-sync python .agents/scripts/verify_gate.py`).
   - **Lock Claim Row:** Provide the 1-row markdown snippet to add to `.agents/state/ACTIVE_WORK.md`.
4. **Approval Gate:**
   - Do NOT edit application files yet. STOP and wait for explicit human approval or edits to the plan.
