"""The demo is in memory. Each real archive is one private snapshot."""

import errno
import os
import time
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
            _replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)


def _replace(source: Path, target: Path) -> None:
    # Windows refuses to replace a file while a reader or virus scanner has it open.
    for _ in range(40 if os.name == "nt" else 0):
        try:
            return os.replace(source, target)
        except PermissionError:
            time.sleep(0.05)
    os.replace(source, target)


def lock(fd: int) -> None:
    """Wait for an exclusive lock that ends when fd is closed."""
    if os.name != "nt":
        import fcntl

        return fcntl.flock(fd, fcntl.LOCK_EX)
    import msvcrt

    while True:
        try:
            return msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno != errno.EACCES:
                raise
            time.sleep(0.05)


def update(path: Path, change: Callable[[Archive], Archive]) -> Archive:
    """Read, change and save under one lock so concurrent writers queue."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Never delete the lock file: all writers must lock the same inode.
    guard = path.with_name(f"{path.name}.lock")
    if os.name == "nt" and guard.is_symlink():  # Windows has no O_NOFOLLOW.
        raise ValueError("Refusing a linked archive")
    fd = os.open(guard, os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w"):
        lock(fd)
        try:
            current = read(path)
        except FileNotFoundError:
            current = Archive()
        archive = change(current)
        save(path, archive)
    return archive
