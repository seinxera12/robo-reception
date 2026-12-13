#!/usr/bin/env python3
"""Deterministic referential-integrity & hygiene linter for the agent harness (Python 3 stdlib only)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from sync_check import parse_frontmatter, path_matches  # noqa: E402

MANIFEST_REL_PATH = ".agents/harness.json"
PLACEHOLDER_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}|<REPLACE_ME>")
FENCED_BLOCK_RE = re.compile(r"```.*?```", flags=re.DOTALL)
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
HARNESS_PATH_RE = re.compile(r"(?:^|[\s(\"'=])((?:\.agents|\.claude)/[A-Za-z0-9._/\-]+)")
OPTIONAL_LOCAL_PREFIXES = (".agents/state/archive",)


def strip_fenced_blocks(text: str) -> str:
    return FENCED_BLOCK_RE.sub("", text)


def parse_skill_frontmatter(text: str) -> tuple[str | None, str | None]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    match = re.match(r"^---\n(.*?)\n---", normalized, flags=re.DOTALL)
    if not match:
        return None, None
    name: str | None = None
    desc: str | None = None
    for line in match.group(1).splitlines():
        if line.startswith("name:"):
            name = line.split(":", 1)[1].strip().strip("\"'")
        elif line.startswith("description:"):
            desc = line.split(":", 1)[1].strip().strip("\"'")
    return name, desc


def collect_docs_to_scan(root: Path, tracked_docs: list[str]) -> list[Path]:
    candidates: list[Path] = [
        root / "AGENTS.md",
        root / "CLAUDE.md",
        root / MANIFEST_REL_PATH,
        *(root / rel for rel in tracked_docs),
    ]
    skills_dir = root / ".agents" / "skills"
    if skills_dir.exists():
        candidates.extend(sorted(skills_dir.glob("*/SKILL.md")))
    claude_cmds = root / ".claude" / "commands"
    if claude_cmds.exists():
        candidates.extend(sorted(claude_cmds.glob("*.md")))

    seen: set[Path] = set()
    unique: list[Path] = []
    for p in candidates:
        if p.exists() and p not in seen:
            seen.add(p)
            unique.append(p)
    return unique


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    errors: list[str] = []
    warnings: list[str] = []

    manifest_path = root / MANIFEST_REL_PATH
    if not manifest_path.exists():
        print(f"[harness_lint] ERROR: Missing {MANIFEST_REL_PATH}", file=sys.stderr)
        return 1

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[harness_lint] ERROR: Invalid JSON in {MANIFEST_REL_PATH}: {exc}", file=sys.stderr)
        return 1

    tracked_docs: list[str] = manifest.get("tracked_docs", [])
    budgets: dict[str, int] = manifest.get("budgets", {})
    snapshot_rel: str = manifest.get("snapshot_file", ".agents/state/CODEBASE_FACTS.md")

    if not tracked_docs:
        errors.append(f"{MANIFEST_REL_PATH}: `tracked_docs` is empty.")
    if not (root / snapshot_rel).exists():
        errors.append(f"Snapshot file does not exist: {snapshot_rel}")

    # 1. Tracked doc frontmatter & non-self/non-cross-watching check
    all_watched: list[tuple[str, str]] = []
    for rel_doc in tracked_docs:
        doc_path = root / rel_doc
        if not doc_path.exists():
            errors.append(f"Missing tracked doc: {rel_doc}")
            continue
        try:
            last_commit, watched_paths, _ = parse_frontmatter(doc_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            errors.append(f"{rel_doc}: {exc}")
            continue
        if not last_commit:
            errors.append(f"{rel_doc}: Missing `last_synced_commit` in frontmatter.")
        if not watched_paths:
            errors.append(f"{rel_doc}: Empty `watched_paths` in frontmatter.")
        for wp in watched_paths:
            all_watched.append((rel_doc, wp))

    for rel_doc in tracked_docs:
        for watcher_doc, wp in all_watched:
            if path_matches(rel_doc, wp):
                errors.append(
                    f"Sync loop risk: tracked doc `{rel_doc}` matches `watched_paths` entry `{wp}` in `{watcher_doc}`."
                )

    # 2. Line budgets
    for rel_path, max_lines in budgets.items():
        target = root / rel_path
        if not target.exists():
            errors.append(f"Budget target missing: {rel_path}")
            continue
        line_count = len(target.read_text(encoding="utf-8").splitlines())
        if line_count > int(max_lines):
            errors.append(f"Line budget exceeded: {rel_path} has {line_count} lines (max {max_lines}).")

    # 3. Unresolved placeholders & inline path referential integrity
    scan_files = collect_docs_to_scan(root, tracked_docs)
    for file_path in scan_files:
        rel = file_path.relative_to(root).as_posix()
        text = file_path.read_text(encoding="utf-8")

        placeholders = sorted(set(PLACEHOLDER_RE.findall(text)))
        if placeholders:
            errors.append(f"Unresolved placeholder(s) in {rel}: {', '.join(placeholders)}")

        if file_path.suffix == ".md":
            prose_only = strip_fenced_blocks(text)
            for code_span in INLINE_CODE_RE.findall(prose_only):
                if any(ch in code_span for ch in ("*", "<", ">", "{", "}", "...")):
                    continue
                for match in HARNESS_PATH_RE.finditer(code_span):
                    ref_path = match.group(1).rstrip(".,:;)")
                    norm_ref = ref_path.rstrip("/")
                    if any(norm_ref == p or norm_ref.startswith(f"{p}/") for p in OPTIONAL_LOCAL_PREFIXES):
                        continue
                    if not (root / norm_ref).exists():
                        errors.append(f"Broken path reference in {rel}: `{ref_path}` does not exist.")

    # 4. Cross-tool parity (AGENTS.md, CLAUDE.md, .agents/skills <-> .claude/commands)
    claude_md = root / "CLAUDE.md"
    if not claude_md.exists():
        errors.append("Missing root CLAUDE.md.")
    elif "@AGENTS.md" not in claude_md.read_text(encoding="utf-8"):
        errors.append("CLAUDE.md must reference `@AGENTS.md`.")

    skills_dir = root / ".agents" / "skills"
    claude_cmds_dir = root / ".claude" / "commands"
    skill_names: set[str] = set()
    if skills_dir.exists():
        for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
            folder_name = skill_md.parent.name
            skill_names.add(folder_name)
            s_name, s_desc = parse_skill_frontmatter(skill_md.read_text(encoding="utf-8"))
            if not s_name or not s_desc:
                errors.append(f"{skill_md.relative_to(root).as_posix()}: Missing `name` or `description` frontmatter.")
            elif s_name != folder_name:
                errors.append(
                    f"{skill_md.relative_to(root).as_posix()}: Frontmatter name `{s_name}` != folder `{folder_name}`."
                )
    else:
        errors.append("Missing `.agents/skills/` directory.")

    cmd_names: set[str] = set()
    if claude_cmds_dir.exists():
        for cmd_md in sorted(claude_cmds_dir.glob("*.md")):
            cmd_name = cmd_md.stem
            cmd_names.add(cmd_name)
            expected_ref = f".agents/skills/{cmd_name}/SKILL.md"
            if expected_ref not in cmd_md.read_text(encoding="utf-8"):
                errors.append(f".claude/commands/{cmd_name}.md must point to `{expected_ref}`.")
    else:
        errors.append("Missing `.claude/commands/` directory.")

    for missing_shim in sorted(skill_names - cmd_names):
        errors.append(f"Missing Claude command shim `.claude/commands/{missing_shim}.md` for skill `{missing_shim}`.")
    for orphan_shim in sorted(cmd_names - skill_names):
        errors.append(f"Orphan Claude command shim `.claude/commands/{orphan_shim}.md` (no matching skill).")

    # 5. Repository hygiene
    gitignore = root / ".gitignore"
    if not gitignore.exists():
        errors.append("Missing `.gitignore`.")
    else:
        gi_lines = [line.strip() for line in gitignore.read_text(encoding="utf-8").splitlines()]
        if not any(line in (".agents/state/archive/", ".agents/state/archive") for line in gi_lines):
            errors.append("`.gitignore` must ignore `.agents/state/archive/`.")

    gitattributes = root / ".gitattributes"
    if not gitattributes.exists():
        warnings.append("Missing `.gitattributes` (recommended: `*.py text eol=lf` and `*.sh text eol=lf`).")
    else:
        ga_text = gitattributes.read_text(encoding="utf-8")
        if "*.py" not in ga_text or "eol=lf" not in ga_text:
            warnings.append("`.gitattributes` should enforce `*.py text eol=lf`.")

    if (root / ".agents" / "scripts" / "__pycache__").exists():
        errors.append("Found `.agents/scripts/__pycache__/` — delete it and ensure `sys.dont_write_bytecode = True`.")

    for w in warnings:
        print(f"[harness_lint] WARNING: {w}")
    for e in errors:
        print(f"[harness_lint] ERROR: {e}", file=sys.stderr)

    if errors:
        print(f"\n[harness_lint] FAILED with {len(errors)} error(s) and {len(warnings)} warning(s).", file=sys.stderr)
        return 1

    print(
        f"[harness_lint] PASSED ({len(tracked_docs)} tracked docs, {len(skill_names)} skills, "
        f"{len(warnings)} warning(s))."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())