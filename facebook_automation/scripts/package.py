"""Build a distributable archive that cannot contain credentials.

Zipping the working directory is how a 315 MB archive containing live Facebook
and Instagram session cookies - plus Chromium's saved-password store - came to
exist at the repo root. This script exists so nobody has to remember which
directories are dangerous: it works from an explicit allowlist of source files
and refuses to run if anything sensitive somehow matches.

    python scripts/package.py                 # -> dist/facebook_automation.zip
    python scripts/package.py --out /tmp/x.zip

Run it from the project directory.
"""
from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Only these are ever included. An allowlist fails closed: a new directory of
# secrets added later is excluded by default rather than silently swept in.
INCLUDE_FILES = (
    "main.py",
    "config.py",
    "platforms.py",
    "login.py",
    "messenger.py",
    "monitor.py",
    "notifier.py",
    "logger.py",
    "rotation.py",
    "health.py",
    "utils.py",
    "service.py",
    "dashboard.py",
    "diagnose.py",
    "requirements.txt",
    "requirements-dev.txt",
    "pyproject.toml",
    "README.md",
    ".streamlit/config.toml",
    "data/messages.txt",
    "data/pages.example.csv",
    "scripts/package.py",
)

INCLUDE_GLOBS = (
    "tests/*.py",
    # The presentation layer. Globbed rather than listed file-by-file because
    # this tree changes far more often than the rest of the codebase, and every
    # file added to it would otherwise be silently dropped from the archive.
    "ui/*.py",
    "ui/components/*.py",
    "ui/views/*.py",
)

# Belt and braces: if any of these ever appear in the file list, refuse to write
# the archive rather than producing one that leaks.
FORBIDDEN_PARTS = ("session", "user_data", "storage_state", ".venv", "logs")

# Directories that legitimately hold .py files we do not ship. Kept separate
# from FORBIDDEN_PARTS: those indicate a leak and abort the build, these are
# merely uninteresting.
SKIP_PARTS = ("__pycache__", ".pytest_cache", "build", "dist", ".git")


def collect() -> list[Path]:
    """Return the files to archive, resolving globs and skipping absentees."""
    selected: list[Path] = []
    for name in INCLUDE_FILES:
        path = BASE_DIR / name
        if path.is_file():
            selected.append(path)
        else:
            print(f"  ! skipping missing file: {name}")
    for pattern in INCLUDE_GLOBS:
        selected.extend(sorted(BASE_DIR.glob(pattern)))
    return selected


def assert_complete(paths: list[Path]) -> None:
    """Abort if a Python module on disk is not going into the archive.

    The allowlist fails *closed*, which is exactly right for secrets: a new
    directory of credentials is excluded by default. But the same property makes
    it fail *silently* for source — a module added after this list was written is
    simply left out, and the first sign of trouble is an ImportError on someone
    else's machine.

    This check caught exactly that: `service.py` and the entire `ui/` tree were
    missing for several releases, so any archive built in that window produced a
    dashboard that could not start. Listing every module is a rule nobody
    remembers to follow; failing the build is a rule that enforces itself.
    """
    selected = {path.resolve() for path in paths}
    orphans = []
    for candidate in BASE_DIR.rglob("*.py"):
        parts = {part.lower() for part in candidate.relative_to(BASE_DIR).parts}
        if parts.intersection(FORBIDDEN_PARTS) or parts.intersection(SKIP_PARTS):
            continue
        if candidate.resolve() not in selected:
            orphans.append(candidate.relative_to(BASE_DIR).as_posix())
    if orphans:
        listing = "\n  ".join(sorted(orphans))
        raise SystemExit(
            "refusing to package an incomplete archive - these modules exist "
            "but are not in INCLUDE_FILES/INCLUDE_GLOBS:\n  "
            + listing
            + "\n\nAdd them (or a covering glob) to scripts/package.py."
        )


def assert_safe(paths: list[Path]) -> None:
    """Abort if any selected path looks like credential or environment data."""
    for path in paths:
        parts = {part.lower() for part in path.relative_to(BASE_DIR).parts}
        hit = parts.intersection(FORBIDDEN_PARTS)
        if hit:
            raise SystemExit(
                f"refusing to package {path.relative_to(BASE_DIR)}: "
                f"matches forbidden path component {sorted(hit)}"
            )


def build(out: Path) -> None:
    """Write the archive to *out*."""
    files = collect()
    assert_safe(files)
    assert_complete(files)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(BASE_DIR))
    size_kb = out.stat().st_size / 1024
    modules = sum(1 for f in files if f.suffix == ".py")
    print(f"\nWrote {out} ({len(files)} files, {modules} modules, {size_kb:.0f} KB)")
    print("Contains source only - no session, logs, data or virtualenv.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=BASE_DIR / "dist" / "facebook_automation.zip",
        help="output archive path",
    )
    args = parser.parse_args()
    build(args.out)


if __name__ == "__main__":
    sys.exit(main())
