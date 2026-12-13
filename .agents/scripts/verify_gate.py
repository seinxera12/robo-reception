#!/usr/bin/env python3
"""Manifest-driven, cross-OS fast verification gate (Python 3 stdlib only)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

MANIFEST_REL_PATH = ".agents/harness.json"


def load_manifest(root: Path) -> dict:
    manifest_path = root / MANIFEST_REL_PATH
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing harness manifest: {MANIFEST_REL_PATH}")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def parse_semver(raw: str) -> tuple[int, int, int] | None:
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", raw)
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))


def resolve_command(cmd: list[str]) -> list[str]:
    if not cmd:
        raise ValueError("Empty command in verify_gate configuration")
    exe = cmd[0]
    resolved = shutil.which(exe)
    if resolved:
        return [resolved, *cmd[1:]]
    return cmd


def check_prereqs(root: Path, prereqs: list[dict]) -> int:
    for item in prereqs:
        rel_path = item.get("path", "").strip()
        if not rel_path:
            continue
        if not (root / rel_path).exists():
            hint = item.get("missing_hint", f"Missing required path: {rel_path}")
            print(f"[verify_gate] {hint}", file=sys.stderr)
            return 1
    return 0


def check_runtime_guards(root: Path, guards: list[dict]) -> int:
    for guard in guards:
        name = guard.get("name", "runtime")
        cmd = guard.get("command", [])
        min_ver_str = guard.get("min_version", "").strip()
        if not cmd or not min_ver_str:
            continue

        bypass_env = guard.get("bypass_env", "").strip()
        bypass_contains = guard.get("bypass_contains", "").strip()
        if bypass_env and bypass_contains:
            env_val = os.environ.get(bypass_env, "")
            if bypass_contains in env_val:
                print(f"[verify_gate] Runtime guard '{name}' bypassed via {bypass_env}.")
                continue

        min_ver = parse_semver(min_ver_str)
        if not min_ver:
            print(f"[verify_gate] Invalid min_version '{min_ver_str}' for guard '{name}'.", file=sys.stderr)
            return 1

        try:
            resolved = resolve_command(cmd)
            proc = subprocess.run(
                resolved,
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except FileNotFoundError:
            hint = guard.get("install_hint", f"Install {name} >= {min_ver_str}.")
            print(f"[verify_gate] Runtime '{name}' not found on PATH ({cmd[0]}). {hint}", file=sys.stderr)
            return 1

        combined = f"{proc.stdout}\n{proc.stderr}".strip()
        detected = parse_semver(combined)
        if proc.returncode != 0 or not detected:
            print(f"[verify_gate] Could not determine version for '{name}' from: {combined}", file=sys.stderr)
            return 1

        if detected < min_ver:
            detected_str = ".".join(str(x) for x in detected)
            hint = guard.get("install_hint", f"Upgrade {name} to >= {min_ver_str}.")
            print(
                f"[verify_gate] {name} {detected_str} detected; minimum required is {min_ver_str}. {hint}",
                file=sys.stderr,
            )
            return 1

    return 0


def run_verify_steps(root: Path, steps: list[dict]) -> int:
    if not steps:
        print("[verify_gate] WARNING: No verify_steps configured in .agents/harness.json.", file=sys.stderr)
        return 0

    total_start = time.monotonic()
    for step in steps:
        name = step.get("name", "step")
        cmd = step.get("command", [])
        step_cwd = root / step["cwd"] if step.get("cwd") else root
        if not cmd:
            continue

        print(f"\n[verify_gate] ==> {name}: {' '.join(cmd)}")
        step_start = time.monotonic()
        try:
            resolved = resolve_command(cmd)
            proc = subprocess.run(resolved, cwd=step_cwd)
        except FileNotFoundError:
            print(f"[verify_gate] Command not found for step '{name}': {cmd[0]}", file=sys.stderr)
            return 1

        elapsed = time.monotonic() - step_start
        if proc.returncode != 0:
            print(f"[verify_gate] FAILED '{name}' (exit {proc.returncode}) after {elapsed:.2f}s.", file=sys.stderr)
            return proc.returncode
        print(f"[verify_gate] PASSED '{name}' ({elapsed:.2f}s)")

    total_elapsed = time.monotonic() - total_start
    print(f"\n[verify_gate] All {len(steps)} checks passed in {total_elapsed:.2f}s.")
    return 0


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    manifest = load_manifest(root)

    rc = check_prereqs(root, manifest.get("prereq_paths", []))
    if rc != 0:
        return rc

    rc = check_runtime_guards(root, manifest.get("runtime_guards", []))
    if rc != 0:
        return rc

    return run_verify_steps(root, manifest.get("verify_steps", []))


if __name__ == "__main__":
    raise SystemExit(main())