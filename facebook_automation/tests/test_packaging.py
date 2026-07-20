"""Tests for the distributable build.

These exist because the packaging allowlist silently shipped a broken archive
for several releases: ``service.py`` and the entire ``ui/`` tree were never
added to it, so any zip built in that window produced a dashboard that could not
import. The allowlist failing *closed* is correct for secrets and wrong for
source, and nothing noticed because a missing module produces no error until
someone unzips it somewhere else.
"""
from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

BASE = pathlib.Path(__file__).resolve().parent.parent
SKIP_DIRS = {".venv", "__pycache__", ".pytest_cache", "build", "dist", ".git"}


def _load_package_script():
    """Import ``scripts/package.py`` without needing it to be a package."""
    spec = importlib.util.spec_from_file_location(
        "_package_script", BASE / "scripts" / "package.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["_package_script"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def package():
    return _load_package_script()


def _source_modules() -> set:
    return {
        path.relative_to(BASE).as_posix()
        for path in BASE.rglob("*.py")
        if not SKIP_DIRS.intersection(path.relative_to(BASE).parts)
    }


def test_every_source_module_is_packaged(package):
    """The check that would have caught the broken archive.

    Deliberately compares against the filesystem rather than a hand-maintained
    list: a list is exactly the thing that went stale.
    """
    selected = {p.relative_to(BASE).as_posix() for p in package.collect()}
    missing = sorted(_source_modules() - selected)
    assert not missing, (
        "these modules exist but would not be shipped:\n  "
        + "\n  ".join(missing)
        + "\nAdd them (or a covering glob) to scripts/package.py"
    )


def test_the_application_entry_points_are_packaged(package):
    """Belt and braces on the modules whose absence breaks startup outright."""
    selected = {p.relative_to(BASE).as_posix() for p in package.collect()}
    for required in ("main.py", "dashboard.py", "diagnose.py", "config.py",
                     "platforms.py", "service.py", "ui/theme.py",
                     "ui/views/overview.py"):
        assert required in selected, f"{required} is not in the distributable"


def test_completeness_check_actually_fails(package, tmp_path, monkeypatch):
    """The guard must reject an incomplete selection, not just warn.

    Without this, a future refactor could turn assert_complete into a no-op and
    every other test here would still pass.
    """
    everything = package.collect()
    crippled = [p for p in everything if p.name != "config.py"]
    with pytest.raises(SystemExit) as excinfo:
        package.assert_complete(crippled)
    assert "config.py" in str(excinfo.value)


def test_secrets_are_still_refused(package, tmp_path):
    """The fail-closed property must survive the fail-loud addition."""
    with pytest.raises(SystemExit) as excinfo:
        package.assert_safe([BASE / "session" / "storage_state.json"])
    assert "refusing to package" in str(excinfo.value)


@pytest.mark.parametrize("leaky", [
    "session/user_data/Default/Cookies",
    "logs/history.csv",
    ".venv/pyvenv.cfg",
])
def test_known_leak_paths_are_refused(package, leaky):
    with pytest.raises(SystemExit):
        package.assert_safe([BASE / leaky])
