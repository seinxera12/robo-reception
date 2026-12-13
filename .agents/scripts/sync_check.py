#!/usr/bin/env python3
"""Manifest-driven, commit-anchored & working-tree state sync checker (Python 3 stdlib only)."""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from repo_snapshot import generate_snapshot  # noqa: E402

MANIFEST_REL_PATH = ".agents/harness.json"


def load_manifest(root: Path) -> dict:
    manifest_path = root / MANIFEST_REL_PATH
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing harness manifest: {MANIFEST_REL_PATH}")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def run_git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc


def parse_frontmatter(text: str) -> tuple[str | None, list[str], str]:
    """Return (last_synced_commit, watched_paths, body) supporting block and inline YAML lists."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    match = re.match(r"^---\n(.*?)\n---\n?(.*)$", normalized, flags=re.DOTALL)
    if not match:
        raise ValueError("Missing YAML frontmatter delimited by ---")
    fm_block, body = match.group(1), match.group(2)

    last_commit: str | None = None
    watched_paths: list[str] = []
    in_watched = False

    for line in fm_block.splitlines():
        if re.match(r"^\s*$", line) or line.lstrip().startswith("#"):
            continue
        if line.startswith("last_synced_commit:"):
            in_watched = False
            raw_val = line.split(":", 1)[1].strip().strip("\"'")
            last_commit = raw_val or None
        elif line.startswith("watched_paths:"):
            rest = line.split(":", 1)[1].strip()
            if rest.startswith("[") and rest.endswith("]"):
                in_watched = False
                inner = rest[1:-1].strip()
                if inner:
                    for part in inner.split(","):
                        item = part.strip().strip("\"'")
                        if item:
                            watched_paths.append(item)
            else:
                in_watched = True
        elif in_watched and re.match(r"^\s*-\s+", line):
            item = re.sub(r"^\s*-\s+", "", line).strip().strip("\"'")
            if item:
                watched_paths.append(item)
        else:
            in_watched = False

    return last_commit, watched_paths, body


def anchor_last_synced_commit(doc_path: Path, new_commit: str) -> bool:
    """Update last_synced_commit in place with LF newlines. Returns True if modified."""
    original = doc_path.read_text(encoding="utf-8")
    normalized = original.replace("\r\n", "\n").replace("\r", "\n")
    updated, count = re.subn(
        r"^(last_synced_commit:\s*)(.+)$",
        rf"\g<1>{new_commit}",
        normalized,
        count=1,
        flags=re.MULTILINE,
    )
    if count == 0:
        raise ValueError(f"Missing `last_synced_commit` field in {doc_path}")
    if updated == normalized and original == normalized:
        return False
    doc_path.write_text(updated, encoding="utf-8", newline="\n")
    return True


def path_matches(changed_path: str, watched: str) -> bool:
    norm_changed = changed_path.replace("\\", "/").lstrip("./")
    norm_watched = watched.replace("\\", "/").lstrip("./")
    if norm_watched.endswith("/"):
        return norm_changed.startswith(norm_watched)
    if norm_changed == norm_watched or norm_changed.startswith(f"{norm_watched}/"):
        return True
    return fnmatch.fnmatch(norm_changed, norm_watched)


def is_diff_excluded(rel_path: str, snapshot_rel: str, excluded_basenames: set[str]) -> bool:
    norm = rel_path.replace("\\", "/").lstrip("./")
    if norm == snapshot_rel.replace("\\", "/").lstrip("./"):
        return True
    name = norm.rsplit("/", 1)[-1]
    return name in excluded_basenames or name.endswith(".snap")


def get_working_tree_files(root: Path) -> tuple[list[str], list[str]]:
    """Return (uncommitted_tracked, untracked) repo-relative POSIX paths."""
    proc = run_git(root, "status", "--porcelain", "-uall")
    tracked: set[str] = set()
    untracked: set[str] = set()

    for raw in proc.stdout.splitlines():
        if len(raw) < 4:
            continue
        xy = raw[:2]
        if xy == "!!":
            continue
        path_part = raw[3:]
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1]
        path_part = path_part.strip()
        if len(path_part) >= 2 and path_part[0] == '"' and path_part[-1] == '"':
            path_part = path_part[1:-1]
        path_part = path_part.replace("\\", "/").lstrip("./")
        if not path_part:
            continue
        if xy == "??":
            untracked.add(path_part)
        else:
            tracked.add(path_part)

    return sorted(tracked), sorted(untracked)


def format_bounded_diff(
    root: Path,
    base_ref: str,
    files: list[str],
    snapshot_rel: str,
    excluded_basenames: set[str],
    max_file_lines: int,
    max_total_lines: int,
    staged_and_worktree: bool = False,
) -> str:
    diff_files = [f for f in files if not is_diff_excluded(f, snapshot_rel, excluded_basenames)]
    if not diff_files:
        return "(all changed files are lockfiles/snapshots — excluded from inline diff)"

    all_lines: list[str] = []
    omitted_lines = 0
    total_used = 0

    for rel in diff_files:
        if staged_and_worktree:
            proc = run_git(root, "diff", "HEAD", "--", rel)
        else:
            proc = run_git(root, "diff", f"{base_ref}..HEAD", "--", rel)
        file_lines = proc.stdout.splitlines()
        if not file_lines:
            continue

        if len(file_lines) > max_file_lines:
            omitted_lines += len(file_lines) - max_file_lines
            file_lines = file_lines[:max_file_lines]

        remaining = max_total_lines - total_used
        if remaining <= 0:
            omitted_lines += len(file_lines)
            continue

        if len(file_lines) > remaining:
            omitted_lines += len(file_lines) - remaining
            file_lines = file_lines[:remaining]

        all_lines.extend(file_lines)
        total_used += len(file_lines)

    if omitted_lines > 0:
        all_lines.append(f"[TRUNCATED: {omitted_lines} lines omitted — inspect listed files directly]")

    return "\n".join(all_lines) if all_lines else "(empty)"


def format_untracked_preview(
    root: Path,
    files: list[str],
    snapshot_rel: str,
    excluded_basenames: set[str],
    max_file_lines: int,
    max_total_lines: int,
) -> str:
    preview_files = [f for f in files if not is_diff_excluded(f, snapshot_rel, excluded_basenames)]
    if not preview_files:
        return "(all untracked files are lockfiles/snapshots — excluded from preview)"

    all_lines: list[str] = []
    omitted_lines = 0
    total_used = 0

    for rel in preview_files:
        file_path = root / rel
        if not file_path.is_file():
            continue
        raw_bytes = file_path.read_bytes()
        if b"\x00" in raw_bytes[:4096]:
            file_lines = [f"+++ [UNTRACKED] {rel} (binary file)"]
        else:
            body_lines = raw_bytes.decode("utf-8", errors="replace").splitlines()
            file_lines = [f"+++ [UNTRACKED] {rel}", *(f"+{line}" for line in body_lines)]

        if len(file_lines) > max_file_lines:
            omitted_lines += len(file_lines) - max_file_lines
            file_lines = file_lines[:max_file_lines]

        remaining = max_total_lines - total_used
        if remaining <= 0:
            omitted_lines += len(file_lines)
            continue

        if len(file_lines) > remaining:
            omitted_lines += len(file_lines) - remaining
            file_lines = file_lines[:remaining]

        all_lines.extend(file_lines)
        total_used += len(file_lines)

    if omitted_lines > 0:
        all_lines.append(f"[TRUNCATED: {omitted_lines} lines omitted — inspect listed files directly]")

    return "\n".join(all_lines) if all_lines else "(empty)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check commit-anchored agent state sync.")
    parser.add_argument(
        "--anchor",
        action="store_true",
        help="Update last_synced_commit to HEAD across all tracked docs if no watched paths are dirty.",
    )
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parents[2]
    manifest = load_manifest(root)

    tracked_docs: list[str] = manifest.get("tracked_docs", [])
    snapshot_rel: str = manifest.get("snapshot_file", ".agents/state/CODEBASE_FACTS.md")
    diff_limits: dict = manifest.get("diff_limits", {})
    max_log_lines = int(diff_limits.get("max_log_lines", 30))
    max_file_lines = int(diff_limits.get("max_file_diff_lines", 40))
    max_total_lines = int(diff_limits.get("max_total_diff_lines", 200))
    excluded_basenames = set(diff_limits.get("excluded_basenames", []))

    snapshot_file = root / snapshot_rel
    before_snapshot = snapshot_file.read_text(encoding="utf-8") if snapshot_file.exists() else None
    snapshot_path = generate_snapshot(root)
    after_snapshot = snapshot_path.read_text(encoding="utf-8")
    snap_state = "unchanged" if before_snapshot == after_snapshot else "updated"
    print(f"[sync_check] Snapshot {snapshot_path.relative_to(root).as_posix()} ({snap_state})")

    head = run_git(root, "rev-parse", "HEAD").stdout.strip()
    uncommitted_tracked, untracked_files = get_working_tree_files(root)

    drifted_reports: list[str] = []
    working_tree_blockers: list[str] = []
    valid_doc_paths: list[tuple[str, Path]] = []

    for rel_doc in tracked_docs:
        doc_path = root / rel_doc
        if not doc_path.exists():
            msg = f"=== DRIFT: {rel_doc} ===\nReason: Missing tracked state doc listed in {MANIFEST_REL_PATH}."
            drifted_reports.append(msg)
            working_tree_blockers.append(msg)
            continue

        try:
            last_commit, watched_paths, _ = parse_frontmatter(doc_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            msg = f"=== DRIFT: {rel_doc} ===\nReason: Invalid YAML frontmatter ({exc})."
            drifted_reports.append(msg)
            working_tree_blockers.append(msg)
            continue

        if not watched_paths:
            msg = f"=== DRIFT: {rel_doc} ===\nReason: Empty watched_paths in frontmatter — cannot verify sync."
            drifted_reports.append(msg)
            working_tree_blockers.append(msg)
            continue

        uncommitted_matched = [
            f for f in uncommitted_tracked if any(path_matches(f, wp) for wp in watched_paths)
        ]
        untracked_matched = [
            f for f in untracked_files if any(path_matches(f, wp) for wp in watched_paths)
        ]

        if uncommitted_matched or untracked_matched:
            blocker_reasons: list[str] = []
            if uncommitted_matched:
                blocker_reasons.append(f"{len(uncommitted_matched)} [UNCOMMITTED] watched file(s)")
            if untracked_matched:
                blocker_reasons.append(f"{len(untracked_matched)} [UNTRACKED] watched file(s)")
            working_tree_blockers.append(
                f"=== BLOCKED: {rel_doc} ===\nReason: {'; '.join(blocker_reasons)}\n"
                + "Files: "
                + ", ".join(
                    [*(f"[UNCOMMITTED] {p}" for p in uncommitted_matched), *(f"[UNTRACKED] {p}" for p in untracked_matched)]
                )
            )

        if not last_commit:
            drifted_reports.append(
                f"=== DRIFT: {rel_doc} ===\nReason: Missing `last_synced_commit` in YAML frontmatter. Re-anchor via /sync-state."
            )
            continue

        valid_doc_paths.append((rel_doc, doc_path))

        sha_check = run_git(root, "cat-file", "-e", f"{last_commit}^{{commit}}", check=False)
        if sha_check.returncode != 0:
            drifted_reports.append(
                "\n".join(
                    [
                        f"=== DRIFT: {rel_doc} (ORPHANED SHA: {last_commit}) ===",
                        f"Warning: Commit `{last_commit}` no longer exists in git history (e.g., rebase/squash/force-push).",
                        f"Action: Run /sync-state to review current state against HEAD ({head[:7]}) and re-anchor.",
                    ]
                )
            )
            continue

        committed_matched: list[str] = []
        commits_behind = 0
        if last_commit != head:
            commits_behind = int(run_git(root, "rev-list", "--count", f"{last_commit}..HEAD").stdout.strip() or "0")
            changed_raw = run_git(root, "diff", "--name-only", f"{last_commit}..HEAD").stdout
            changed_files = [line.strip() for line in changed_raw.splitlines() if line.strip()]
            committed_matched = [
                f for f in changed_files if any(path_matches(f, wp) for wp in watched_paths)
            ]

        if not committed_matched and not uncommitted_matched and not untracked_matched:
            continue

        reasons: list[str] = []
        if committed_matched:
            reasons.append(
                f"{commits_behind} commit(s) behind ({last_commit[:7]}..{head[:7]}), "
                f"{len(committed_matched)} committed file(s)"
            )
        if uncommitted_matched:
            reasons.append(f"{len(uncommitted_matched)} [UNCOMMITTED] watched file(s)")
        if untracked_matched:
            reasons.append(f"{len(untracked_matched)} [UNTRACKED] watched file(s)")

        sections = [f"=== DRIFT: {rel_doc} ===", f"Reason: {'; '.join(reasons)}"]

        if committed_matched:
            log_lines = run_git(
                root, "log", f"{last_commit}..HEAD", "--oneline", "--", *committed_matched
            ).stdout.splitlines()
            if len(log_lines) > max_log_lines:
                extra = len(log_lines) - max_log_lines
                log_lines = log_lines[:max_log_lines] + [f"... ({extra} earlier commits omitted)"]
            stat = run_git(
                root, "diff", f"{last_commit}..HEAD", "--stat", "--", *committed_matched
            ).stdout.strip()
            diff_text = format_bounded_diff(
                root,
                last_commit,
                committed_matched,
                snapshot_rel,
                excluded_basenames,
                max_file_lines,
                max_total_lines,
                staged_and_worktree=False,
            )
            sections.extend(
                [
                    f"Committed watched files ({len(committed_matched)}): {', '.join(committed_matched)}",
                    "--- Commits ---",
                    "\n".join(log_lines) or "(none)",
                    "--- Diff Stat ---",
                    stat or "(none)",
                    "--- Bounded Diff (Committed) ---",
                    diff_text,
                ]
            )

        if uncommitted_matched:
            uncommitted_diff = format_bounded_diff(
                root,
                "HEAD",
                uncommitted_matched,
                snapshot_rel,
                excluded_basenames,
                max_file_lines,
                max_total_lines,
                staged_and_worktree=True,
            )
            sections.extend(
                [
                    "Uncommitted watched files: " + ", ".join(f"[UNCOMMITTED] {p}" for p in uncommitted_matched),
                    "--- Bounded Diff ([UNCOMMITTED]) ---",
                    uncommitted_diff,
                ]
            )

        if untracked_matched:
            untracked_preview = format_untracked_preview(
                root,
                untracked_matched,
                snapshot_rel,
                excluded_basenames,
                max_file_lines,
                max_total_lines,
            )
            sections.extend(
                [
                    "Untracked watched files: " + ", ".join(f"[UNTRACKED] {p}" for p in untracked_matched),
                    "--- Bounded Preview ([UNTRACKED]) ---",
                    untracked_preview,
                ]
            )

        drifted_reports.append("\n".join(sections))

    if args.anchor:
        if working_tree_blockers:
            print(
                "\n[sync_check] Cannot anchor: watched paths have uncommitted/untracked changes or invalid docs.\n"
                "Commit feature code first, then run /sync-state and --anchor.\n"
            )
            print("\n\n".join(working_tree_blockers))
            return 2

        anchored: list[str] = []
        for rel_doc, doc_path in valid_doc_paths:
            if anchor_last_synced_commit(doc_path, head):
                anchored.append(rel_doc)
        if anchored:
            print(f"[sync_check] Anchored last_synced_commit -> {head[:7]} in: {', '.join(anchored)}")
        else:
            print(f"[sync_check] All tracked docs already anchored at HEAD ({head[:7]}).")
        return 0

    if drifted_reports:
        print("\n[sync_check] Drift detected — /sync-state is required (read-only check; no docs modified).\n")
        print("\n\n".join(drifted_reports))
        return 2

    print(f"[sync_check] In sync at HEAD ({head[:7]}); no watched paths changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())