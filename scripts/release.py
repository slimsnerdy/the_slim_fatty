#!/usr/bin/env python3
"""
Release helper for theslimfatty.com.

Usage:
    uv run python scripts/release.py --check
    uv run python scripts/release.py 1.1.1
"""

import argparse
from pathlib import Path
import re
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = REPO_ROOT / "the_slim_fatty" / "settings.py"

APP_VERSION_RE = re.compile(r"""^(APP_VERSION\s*=\s*)(['"])([^'"]+)\2""", re.MULTILINE)
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")


def _run_git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=check,
    )


def _normalize_version(raw: str) -> str:
    cleaned = raw.strip().lstrip("vV")
    if not SEMVER_RE.match(cleaned):
        raise ValueError(
            f"Invalid semantic version '{raw}'. Expected format like '1.1.1' or '1.2.0-beta'."
        )
    return cleaned


def _read_settings_version() -> str:
    content = SETTINGS_PATH.read_text(encoding="utf-8")
    match = APP_VERSION_RE.search(content)
    if not match:
        raise RuntimeError(f"Could not find APP_VERSION assignment in {SETTINGS_PATH}.")
    return match.group(3).strip()


def _write_settings_version(version: str) -> None:
    content = SETTINGS_PATH.read_text(encoding="utf-8")
    new_content, count = APP_VERSION_RE.subn(rf"\g<1>'{version}'", content, count=1)
    if count != 1:
        raise RuntimeError(f"Failed to update APP_VERSION in {SETTINGS_PATH}.")
    SETTINGS_PATH.write_text(new_content, encoding="utf-8")


def _get_latest_git_tag() -> str | None:
    proc = _run_git("describe", "--tags", "--abbrev=0", check=False)
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def cmd_check() -> int:
    app_version = _read_settings_version()
    normalized = app_version.lstrip("vV")
    expected_tag = f"v{normalized}"
    latest_tag = _get_latest_git_tag()

    if latest_tag is None:
        print(f"MISMATCH: APP_VERSION='{app_version}', but no Git tags exist yet.", file=sys.stderr)
        return 1

    if latest_tag == expected_tag:
        print(f"OK: APP_VERSION='{app_version}' matches latest Git tag '{latest_tag}'.")
        return 0

    print(
        f"MISMATCH: APP_VERSION='{app_version}' (expected tag '{expected_tag}'), "
        f"but latest Git tag is '{latest_tag}'.",
        file=sys.stderr,
    )
    return 1


def cmd_release(raw_version: str) -> int:
    version = _normalize_version(raw_version)
    tag = f"v{version}"

    branch = _run_git("branch", "--show-current").stdout.strip()
    if branch != "main":
        print(
            f"ERROR: Releases must be created on 'main' (currently on '{branch}').",
            file=sys.stderr,
        )
        return 1

    status = _run_git("status", "--porcelain").stdout.strip()
    if status:
        print(
            "ERROR: Working tree is not clean. Commit or stash existing changes before releasing.",
            file=sys.stderr,
        )
        return 1

    existing_tag = _run_git("tag", "--list", tag).stdout.strip()
    if existing_tag:
        print(f"ERROR: Git tag '{tag}' already exists.", file=sys.stderr)
        return 1

    current_version = _read_settings_version()
    if current_version != version:
        _write_settings_version(version)
        _run_git("add", str(SETTINGS_PATH.relative_to(REPO_ROOT)))
        _run_git("commit", "-m", f"chore: release {tag}")
        print(f"Committed APP_VERSION = '{version}' on main.")
    else:
        print(f"APP_VERSION is already '{version}'; skipping version-bump commit.")

    _run_git("tag", "-a", tag, "-m", f"Release {tag}")
    print(f"Created annotated tag '{tag}' on HEAD.")
    print("\nNext steps:")
    print("  git push origin main --follow-tags")
    print("  eb deploy")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify or bump APP_VERSION in settings.py and create an annotated Git tag."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify APP_VERSION in settings.py matches the latest Git tag.",
    )
    parser.add_argument(
        "version",
        nargs="?",
        help="Target semantic version to release (e.g., 1.1.1).",
    )
    args = parser.parse_args()

    if args.check:
        return cmd_check()

    if not args.version:
        parser.error("Provide a version (e.g. '1.1.1') or pass --check.")

    return cmd_release(args.version)


if __name__ == "__main__":
    raise SystemExit(main())
