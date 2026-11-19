"""Publish complete report batches without replacing any existing destination.

Each file is atomically published with a same-filesystem hard link. A batch is
not simultaneously visible, but ordinary failures roll back files owned by this
call. Process termination/power loss and hostile directory replacement are not
transactional filesystem operations and require manual recovery.
"""
from __future__ import annotations

import os
from pathlib import Path
import tempfile

from patent_agent.errors import OutputError


def validate_paths(paths: list[Path], *, root: Path, cache: Path | None = None) -> list[Path]:
    try:
        resolved = [p.absolute() for p in paths]
        all_paths = resolved + ([cache.absolute()] if cache is not None else [])
        canonical = [p.resolve() for p in all_paths]
        if len(set(canonical)) != len(canonical) or any(
                not p.is_relative_to(root.resolve()) or p == root.resolve() for p in canonical):
            raise OutputError("Output paths must be distinct files within artifacts/")
        if any(os.path.lexists(p) for p in resolved):
            raise OutputError("Report output already exists")
        return resolved
    except (OSError, RuntimeError) as exc:
        raise OutputError("Invalid output paths") from exc


def _identity(path: Path) -> tuple[int, int]:
    info = path.lstat()
    return info.st_dev, info.st_ino


def _remove_owned(path: Path, identity: tuple[int, int]) -> None:
    try:
        if _identity(path) == identity:
            path.unlink()
    except FileNotFoundError:
        pass


def write_reports(contents: list[tuple[Path, str]], *, root: Path) -> None:
    """All contents must already be rendered. Cache files are never batch members."""
    paths = validate_paths([p for p, _ in contents], root=root)
    temporary: list[tuple[Path, tuple[int, int]]] = []
    published: list[tuple[Path, tuple[int, int]]] = []
    try:
        for path, (_, content) in zip(paths, contents, strict=True):
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                             dir=path.parent, prefix=".patent-report-", delete=False) as stream:
                temp = Path(stream.name)
                identity = _identity(temp)
                temporary.append((temp, identity))
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        for path, (temp, identity) in zip(paths, temporary, strict=True):
            # Unlike replace/rename, link fails if another writer won the path.
            os.link(temp, path)
            published.append((path, identity))
        for temp, identity in temporary:
            _remove_owned(temp, identity)
    except BaseException as exc:
        cleanup_failed = False
        for path, identity in reversed(published + temporary):
            try:
                _remove_owned(path, identity)
            except OSError:
                cleanup_failed = True
        if not isinstance(exc, (OSError, UnicodeError)):
            raise
        message = "Report write failed; check output paths and permissions"
        if cleanup_failed:
            message += "; cleanup incomplete, inspect output directory before retrying"
        raise OutputError(message, cleanup_incomplete=cleanup_failed) from exc
