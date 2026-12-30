import os
from pathlib import Path

import pytest

from bmxv.archive import Archive, decide
from bmxv.store import example, read, save


def test_save_private_file_and_load_it(tmp_path):
    path = tmp_path / "private" / "archive.json"
    save(path, example())
    assert read(path) == example()
    if os.name != "nt":  # Windows protects the user folder with its own permissions.
        assert path.stat().st_mode & 0o077 == 0
    assert list(path.parent.iterdir()) == [path]


def test_unsuccessful_replace_leaves_previous_archive(tmp_path, monkeypatch):
    path = tmp_path / "archive.json"
    save(path, example())

    def full_disk(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", full_disk)
    with pytest.raises(OSError):
        save(path, decide(example(), "side-light", "fail"))
    assert read(path) == example()
    assert list(tmp_path.iterdir()) == [path]


def test_refuse_archive_symlink(tmp_path):
    source = tmp_path / "original"
    save(source, example())
    path = tmp_path / "impersonator"
    path.symlink_to(source)
    with pytest.raises((ValueError, OSError)):
        read(path)
    with pytest.raises((ValueError, OSError)):
        save(path, Archive())
    assert read(source) == example()
    assert path.is_symlink()


def test_concurrent_updates_preserve_both_decisions(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from time import sleep
    from bmxv.store import update

    path = tmp_path / "archive.json"
    save(path, example())

    def fail(tip_id):
        def change(archive):
            sleep(0.05)
            return decide(archive, tip_id, "fail")
        update(path, change)

    with ThreadPoolExecutor(2) as executor:
        list(executor.map(fail, ["side-light", "trace-quotes"]))
    assert read(path).rejected == {"side-light", "trace-quotes"}
