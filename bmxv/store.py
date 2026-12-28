"""The demo is in memory. Each real archive is one private snapshot."""

import os
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path
from tempfile import NamedTemporaryFile

from .archive import Archive, Batch, apply
from .i18n import tr


def example() -> Archive:
    raw = files("bmxv").joinpath("example.json").read_bytes()
    batch = Batch.model_validate_json(raw)
    return apply(Archive(), Batch(tips=[tip.model_copy(update={"text": tr(tip.text)}) for tip in batch.tips]))


def read(path: Path) -> Archive:
    if path.is_symlink():
        raise ValueError("Refusing a linked archive")
    return Archive.model_validate_json(path.read_bytes())


def save(path: Path, archive: Archive) -> None:
    if path.is_symlink():
        raise ValueError("Refusing a linked archive")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        pending = Path(tmp.name)
        try:
            tmp.write(archive.model_dump_json(indent=2).encode())
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)


def update(path: Path, change: Callable[[Archive], Archive]) -> Archive:
    """Read, change and save under one lock so concurrent writers queue."""
    import fcntl  # Unavailable on Windows, where the read-only demo must still load.

    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Never delete the lock file: all writers must lock the same inode.
    lock = path.with_name(f"{path.name}.lock")
    fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w"):
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            current = read(path)
        except FileNotFoundError:
            current = Archive()
        archive = change(current)
        save(path, archive)
    return archive
