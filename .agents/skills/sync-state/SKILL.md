---
name: sync-state
description: Deterministically check state drift since last_synced_commit, reconcile only drifted sections of tracked state docs and DEV_WORKFLOW.md, and anchor SHAs cleanly.
---

# Sync State

Keep `.agents/state/` docs and `.agents/DEV_WORKFLOW.md` accurate against shipped code with minimal token spend.

1. **Run Deterministic Drift Check:**
   - Execute `uv run --no-sync python .agents/scripts/sync_check.py`.
   - If exit code is `0`: report that all tracked docs are already in sync (and note whether `.agents/state/CODEBASE_FACTS.md` changed) and STOP.
2. **Handle Working-Tree Blockers First:**
   - If the output flags `[UNCOMMITTED]` or `[UNTRACKED]` watched files, inform the developer that feature code must be committed before anchoring (`uv run --no-sync python .agents/scripts/sync_check.py --anchor` refuses dirty watched paths). Wait for them to commit, or only prepare doc edits without anchoring if explicitly asked for a WIP checkpoint.
3. **Reconcile Only Drifted Docs (Exit Code `2`):**
   - Inspect ONLY the bounded diff output from `uv run --no-sync python .agents/scripts/sync_check.py` (read specific listed files directly ONLY if the diff was truncated and needed for accuracy).
   - **Code overrides prose:** Update only the sections of `.agents/state/ARCHITECTURE.md`, `.agents/state/OPEN_ISSUES.md`, `.agents/state/HANDOFF.md`, and `.agents/DEV_WORKFLOW.md` where actual code/harness behavior diverged.
   - **Keep `HANDOFF.md` bounded:** Prepend at most one concise entry (Commit/Branch, Scope & Change Map, Verification Proof, Contracts/Migrations, Open Risks/Next Step) and keep only the **latest 5 entries** (older entries remain in `git log -p .agents/state/HANDOFF.md`).
   - If `ORPHANED SHA` was reported (e.g., after a rebase or squash), verify each affected doc matches current `HEAD` before anchoring.
4. **Anchor & Validate:**
   - Run `uv run --no-sync python .agents/scripts/sync_check.py --anchor` (never hand-edit `last_synced_commit` SHAs).
   - Run `uv run --no-sync python .agents/scripts/harness_lint.py` to verify line budgets, frontmatter, and path references.
5. **Two-Step Commit Reminder:**
   - Present the concise diff of updated docs and instruct the developer to commit ONLY the synced state docs as a separate commit (never run `git commit --amend` after anchoring), then run `uv run --no-sync python .agents/scripts/sync_check.py` once to confirm exit `0` with a clean `git status`.
