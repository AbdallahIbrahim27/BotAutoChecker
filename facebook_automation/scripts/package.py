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
    "login.py",
    "messenger.py",
    "monitor.py",
    "notifier.py",
    "logger.py",
    "rotation.py",
    "health.py",
    "utils.py",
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

INCLUDE_GLOBS = ("tests/*.py",)

# Belt and braces: if any of these ever appear in the file list, refuse to write
# the archive rather than producing one that leaks.
FORBIDDEN_PARTS = ("session", "user_data", "storage_state", ".venv", "logs")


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
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(BASE_DIR))
    size_kb = out.stat().st_size / 1024
    print(f"\nWrote {out} ({len(files)} files, {size_kb:.0f} KB)")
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
