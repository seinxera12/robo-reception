---
name: pr-handoff
description: Run local verification gates, confirm state sync and harness integrity, and generate a compact, evidence-backed pull request description.
---

# PR Handoff

Prepare a clean, verifiable pull request targeting `dev`.

1. **Run All Deterministic Gates:**
   - Execute `uv run --no-sync python .agents/scripts/verify_gate.py` and record exact pass/fail results and test counts.
   - Execute `uv run --no-sync python .agents/scripts/sync_check.py` and confirm exit code `0` (if exit code is `2`, run `/sync-state` first before opening the PR).
   - Execute `uv run --no-sync python .agents/scripts/harness_lint.py` and confirm exit code `0`.
   - Do NOT claim any check passed without executing it and observing exit `0`.
2. **Inspect Branch Diff Summary:**
   - Run `git log origin/dev..HEAD --oneline` and `git diff origin/dev..HEAD --stat`.
   - Check `.agents/state/ACTIVE_WORK.md` and note which lock row(s) should be removed once this PR merges.
3. **Output Compact PR Summary:**
   - **Title:** Conventional commit style (`feat(...)`, `fix(...)`, `chore(...)`).
   - **Summary:** 2–4 bullets describing user/system impact.
   - **Key Files Changed:** Grouped pointers for reviewers.
   - **Verification Proof:** Exact commands run (`uv run --no-sync python .agents/scripts/verify_gate.py`, `uv run --no-sync python .agents/scripts/sync_check.py`, any integration/migration checks) and observed results.
   - **Contracts / Migrations / Env Vars:** Explicitly state `None` or list breaking changes and new keys.
   - **Post-Merge Checklist:** Merge using a standard **Merge commit** (not Squash/Rebase) so `last_synced_commit` stays valid, and clear the claimed row in `.agents/state/ACTIVE_WORK.md`.
