#!/usr/bin/env python3
"""Deterministic codebase snapshot generator for reception-robo (Python 3 stdlib only)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

MANIFEST_REL_PATH = ".agents/harness.json"


def load_manifest(root: Path) -> dict:
    manifest_path = root / MANIFEST_REL_PATH
    if not manifest_path.exists():
        return {}
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def count_files_recursive(directory: Path, ignore_dirs: set[str]) -> int:
    total = 0
    for item in directory.iterdir():
        if item.is_dir():
            if item.name in ignore_dirs:
                continue
            total += count_files_recursive(item, ignore_dirs)
        elif item.is_file():
            total += 1
    return total


def build_compact_tree(
    root: Path,
    ignore_dirs: set[str],
    summarize_dirs: set[str],
    max_depth: int,
) -> list[str]:
    """Deterministic, depth-bounded tree that summarizes repetitive directories."""
    lines: list[str] = ["."]

    def walk(current: Path, prefix: str, depth: int) -> None:
        if depth > max_depth:
            return
        entries = sorted(
            (e for e in current.iterdir() if not (e.is_dir() and e.name in ignore_dirs)),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        )
        for idx, entry in enumerate(entries):
            is_last = idx == len(entries) - 1
            connector = "└── " if is_last else "├── "
            next_prefix = prefix + ("    " if is_last else "│   ")
            if entry.is_dir():
                if entry.name in summarize_dirs:
                    n_files = count_files_recursive(entry, ignore_dirs)
                    lines.append(f"{prefix}{connector}{entry.name}/ ({n_files} files)")
                else:
                    lines.append(f"{prefix}{connector}{entry.name}/")
                    walk(entry, next_prefix, depth + 1)
            else:
                lines.append(f"{prefix}{connector}{entry.name}")

    walk(root, "", 1)
    return lines


# =============================================================================
# STACK ADAPTERS — Tailored for reception-robo (FastAPI + Alembic + Vanilla FE)
# =============================================================================


def detect_entrypoints(root: Path) -> list[str]:
    """List top-level app entrypoints, FastAPI subpackages, and frontend assets."""
    lines: list[str] = []

    app_dir = root / "app"
    if app_dir.is_dir():
        subdirs = sorted(
            p.name
            for p in app_dir.iterdir()
            if p.is_dir() and not p.name.startswith(".") and p.name != "__pycache__"
        )
        lines.append(f"- `app/main.py`: FastAPI entrypoint (`uvicorn app.main:app`); subpackages: {', '.join(subdirs)}")

        tools_dir = app_dir / "tools"
        if tools_dir.is_dir():
            tool_mods = sorted(
                p.stem for p in tools_dir.glob("*.py") if p.name != "__init__.py"
            )
            if tool_mods:
                lines.append(f"- `app/tools/`: PydanticAI tool modules ({', '.join(tool_mods)})")

    fe_dir = root / "frontend"
    if fe_dir.is_dir():
        fe_files = sorted(p.name for p in fe_dir.iterdir() if p.is_file() and not p.name.startswith("."))
        lines.append(f"- `frontend/` (mounted at `/static`): {', '.join(fe_files)}")

    return lines or ["- None detected"]


def detect_database_artifacts(root: Path) -> list[str]:
    """Summarize Alembic migrations as count + range + latest 3 files."""
    migration_dirs = [
        root / "app" / "db" / "migrations" / "versions",
        root / "alembic" / "versions",
    ]
    lines: list[str] = []
    for mdir in migration_dirs:
        if not mdir.is_dir():
            continue
        items = sorted(
            p.name
            for p in mdir.iterdir()
            if p.is_file() and p.suffix == ".py" and not p.name.startswith(".")
        )
        if not items:
            continue
        rel = mdir.relative_to(root).as_posix()
        latest = ", ".join(f"`{name}`" for name in items[-3:])
        lines.append(f"- `{rel}/`: {len(items)} migrations (`{items[0]}` .. `{items[-1]}`); latest: {latest}")
    if (root / "app" / "db" / "models.py").is_file():
        lines.append("- ORM models: `app/db/models.py` (`Host`, `Appointment`, `AvailabilitySlot`)")
    return lines or ["- None detected"]


def detect_env_keys(root: Path) -> list[str]:
    """Extract sorted environment variable keys from .env*.example files (never reads real .env secrets)."""
    keys: set[str] = set()
    key_re = re.compile(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]{2,})\s*=")
    for env_file in sorted(root.glob(".env*.example")):
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            match = key_re.match(line)
            if match:
                keys.add(match.group(1))
    if not keys:
        return ["- None detected in `.env*.example`"]
    return [f"- `{', '.join(sorted(keys))}`"]


def detect_scripts_and_tests(root: Path, ignore_dirs: set[str]) -> list[str]:
    """Summarize task runner commands and per-directory test file counts."""
    lines: list[str] = []

    if (root / "pyproject.toml").is_file():
        lines.append("- Python/uv project (`pyproject.toml`, `uv.lock`, `.python-version`)")

    makefile = root / "Makefile"
    if makefile.is_file():
        targets = sorted(
            t
            for t in set(
                re.findall(
                    r"^([a-zA-Z0-9_.-]+)\s*:(?!=)",
                    makefile.read_text(encoding="utf-8"),
                    flags=re.MULTILINE,
                )
            )
            if not t.startswith(".")
        )
        if targets:
            lines.append(f"- `Makefile` targets: `{', '.join(targets[:15])}`")

    for test_dir_name in ("tests",):
        tdir = root / test_dir_name
        if not tdir.is_dir():
            continue
        sub_counts: list[str] = []
        for sub in sorted(p for p in tdir.iterdir() if p.is_dir() and p.name not in ignore_dirs):
            sub_counts.append(f"{sub.name}: {count_files_recursive(sub, ignore_dirs)}")
        total = count_files_recursive(tdir, ignore_dirs)
        detail = f" ({', '.join(sub_counts)})" if sub_counts else ""
        lines.append(f"- `{test_dir_name}/`: {total} files{detail}")

    if (root / "test_logging_setup.py").is_file():
        lines.append("- Standalone smoke script: `test_logging_setup.py`")

    return lines or ["- None detected"]


# =============================================================================
# SNAPSHOT RENDERER
# =============================================================================


def generate_snapshot(root: Path) -> Path:
    manifest = load_manifest(root)
    snapshot_rel = manifest.get("snapshot_file", ".agents/state/CODEBASE_FACTS.md")
    snap_cfg = manifest.get("snapshot_config", {})
    ignore_dirs = set(snap_cfg.get("ignore_dirs", [".git", ".venv", "__pycache__", "archive"]))
    summarize_dirs = set(snap_cfg.get("summarize_dirs", ["tests", "versions", "logs"]))
    max_depth = int(snap_cfg.get("max_tree_depth", 3))

    tree_lines = build_compact_tree(root, ignore_dirs, summarize_dirs, max_depth)
    entrypoints = detect_entrypoints(root)
    db_lines = detect_database_artifacts(root)
    env_lines = detect_env_keys(root)
    script_lines = detect_scripts_and_tests(root, ignore_dirs)

    sections = [
        "# Codebase Facts (Auto-Generated)",
        "",
        "> Machine-generated by `.agents/scripts/repo_snapshot.py`. Do NOT hand-edit.",
        "",
        "## Directory Tree",
        "```text",
        *tree_lines,
        "```",
        "",
        "## Entrypoints & Modules",
        *entrypoints,
        "",
        "## Database & Migrations",
        *db_lines,
        "",
        "## Environment Keys (`.env*.example`)",
        *env_lines,
        "",
        "## Scripts & Test Inventory",
        *script_lines,
        "",
    ]

    output_path = root / snapshot_rel
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(sections), encoding="utf-8", newline="\n")
    return output_path


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    out = generate_snapshot(root)
    line_count = len(out.read_text(encoding="utf-8").splitlines())
    print(f"[repo_snapshot] Generated {out.relative_to(root).as_posix()} ({line_count} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
