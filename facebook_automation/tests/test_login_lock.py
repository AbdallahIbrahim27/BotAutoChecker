"""Tests for the Chromium profile lock (M9)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

import config
from login import ProfileLock, ProfileLocked


def test_lock_is_acquired_and_released(sandbox: Path) -> None:
    lock = ProfileLock(config.PROFILE_LOCK_PATH)
    lock.acquire()
    try:
        assert config.PROFILE_LOCK_PATH.exists()
    finally:
        lock.release()


def test_second_acquisition_is_refused(sandbox: Path) -> None:
    """main.py, diagnose.py and the dashboard runner share one profile."""
    first = ProfileLock(config.PROFILE_LOCK_PATH)
    second = ProfileLock(config.PROFILE_LOCK_PATH)
    first.acquire()
    try:
        with pytest.raises(ProfileLocked):
            second.acquire()
    finally:
        first.release()


def test_lock_is_reusable_after_release(sandbox: Path) -> None:
    lock = ProfileLock(config.PROFILE_LOCK_PATH)
    lock.acquire()
    lock.release()

    other = ProfileLock(config.PROFILE_LOCK_PATH)
    other.acquire()      # must not raise
    other.release()


def test_release_is_idempotent(sandbox: Path) -> None:
    lock = ProfileLock(config.PROFILE_LOCK_PATH)
    lock.acquire()
    lock.release()
    lock.release()       # must not raise


def test_context_manager_releases_on_exception(sandbox: Path) -> None:
    with pytest.raises(RuntimeError):
        with ProfileLock(config.PROFILE_LOCK_PATH):
            raise RuntimeError("boom")

    # The lock must be free again despite the exception.
    after = ProfileLock(config.PROFILE_LOCK_PATH)
    after.acquire()
    after.release()


def test_lock_records_the_holding_pid(sandbox: Path) -> None:
    """The PID is written for diagnostics.

    Read after release: on Windows the byte-range lock also blocks reads of the
    locked region from this same process, so the file cannot be inspected while
    it is held.
    """
    lock = ProfileLock(config.PROFILE_LOCK_PATH)
    lock.acquire()
    lock.release()
    assert config.PROFILE_LOCK_PATH.read_text(encoding="ascii").strip() == str(os.getpid())


def test_lock_creates_missing_parent_directory(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "session" / ".profile.lock"
    lock = ProfileLock(target)
    lock.acquire()
    try:
        assert target.exists()
    finally:
        lock.release()
