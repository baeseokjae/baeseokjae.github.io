"""Defensive helpers for per-attempt agent scratch directories.

The module never derives ownership from a directory name: an attempt directory
is claimed only when its owner marker names the expected job and attempt, and a
published result is accepted only when its own manifest names both. A run may
legitimately have two attempts of the same logical job in flight, so every
attempt gets its own directory under one run-owned parent, and cleanup or
reclamation must prove ownership before removing anything.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

ATTEMPT = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
MANIFEST = "result.json"
OWNER = "owner.json"


class OwnershipError(RuntimeError):
    """A directory or manifest does not belong to the expected attempt."""


def _checked_attempt(attempt_id: str) -> str:
    if not isinstance(attempt_id, str) or not ATTEMPT.fullmatch(attempt_id):
        raise ValueError("attempt id must be 1-64 chars of [a-z0-9._-], starting alphanumeric")
    return attempt_id


def write_json_atomic(path: Path, payload: dict) -> Path:
    """Write JSON to a sibling partial name, then rename it into place.

    ``os.replace`` is the Python interface to rename(2); the staged name is in
    the same directory, so it is on the same filesystem and cannot degrade to
    copy-plus-delete.
    """
    path = Path(path)
    staged = path.with_name(path.name + ".partial")
    staged.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    os.replace(staged, path)
    return path


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def publish(staged: Path, final: Path) -> None:
    """Rename a fully written staged file into its public name.

    Both names must be on the same filesystem; check that before renaming so a
    cross-device attempt fails loudly instead of degrading to copy-and-delete.
    """
    staged, final = Path(staged), Path(final)
    if staged.stat().st_dev != final.parent.stat().st_dev:
        raise ValueError("staged file and final name are on different filesystems")
    os.replace(staged, final)


def owns(manifest: object, job_id: str, attempt_id: str) -> bool:
    """True only when the manifest names both the expected job and attempt."""
    if not isinstance(manifest, dict):
        return False
    return manifest.get("job_id") == job_id and manifest.get("attempt") == attempt_id


def allocate(run_parent: Path, job_id: str, attempt_id: str) -> Path:
    """Create a private directory for one attempt and write its owner marker.

    ``mkdtemp`` chooses the random suffix and creates the directory with mode
    0700, so two attempts cannot be handed the same path even when they share
    a parent and a logical job id.
    """
    attempt_id = _checked_attempt(attempt_id)
    run_parent = Path(run_parent)
    workdir = Path(tempfile.mkdtemp(prefix=f"{attempt_id}-", dir=run_parent))
    write_json_atomic(
        workdir / OWNER,
        {"job_id": job_id, "attempt": attempt_id, "created_at": time.time(), "pid": os.getpid()},
    )
    return workdir


def validate_result(workdir: Path, job_id: str, attempt_id: str) -> dict:
    """Return result.json only if its manifest belongs to this attempt."""
    manifest = read_json(Path(workdir) / MANIFEST)
    if not owns(manifest, job_id, attempt_id):
        raise OwnershipError(
            f"result in {Path(workdir).name} does not belong to {job_id}/{attempt_id}"
        )
    return manifest


def remove_attempt(workdir: Path, job_id: str, attempt_id: str) -> None:
    """Remove one attempt's own directory, proving ownership first.

    The owner marker is read before anything is deleted. A missing or
    mismatched marker raises instead of falling back to a blind recursive
    delete of a path that may belong to a peer attempt.
    """
    workdir = Path(workdir)
    marker = read_json(workdir / OWNER)
    if not owns(marker, job_id, attempt_id):
        raise OwnershipError(f"{workdir.name} is not owned by {job_id}/{attempt_id}")
    for child in workdir.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    workdir.rmdir()


def reclaim_stale(
    run_parent: Path,
    job_id: str,
    attempt_id: str,
    older_than_s: float = 3600.0,
    now: float | None = None,
) -> list[str]:
    """Remove stale directories of one attempt, refusing unproven ownership.

    Returns one status per candidate directory. A directory is removed only
    when it is a real directory, its owner marker names this job and attempt,
    and its mtime is older than ``older_than_s``. Callers must not run this
    against a live attempt's directory; it exists for directories left behind
    by a crashed run of the same attempt.
    """
    attempt_id = _checked_attempt(attempt_id)
    now = time.time() if now is None else now
    statuses: list[str] = []
    for path in sorted(Path(run_parent).glob(f"{attempt_id}-*")):
        if path.is_symlink() or not path.is_dir():
            statuses.append("refused:not-a-directory")
            continue
        marker_path = path / OWNER
        if not marker_path.is_file():
            statuses.append("refused:no-marker")
            continue
        try:
            marker = read_json(marker_path)
        except (OSError, ValueError):
            statuses.append("refused:no-marker")
            continue
        if not owns(marker, job_id, attempt_id):
            statuses.append("refused:mismatch")
            continue
        if now - path.stat().st_mtime < older_than_s:
            statuses.append("refused:fresh")
            continue
        shutil.rmtree(path)
        statuses.append("removed")
    return statuses
