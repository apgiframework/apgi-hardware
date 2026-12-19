#!/usr/bin/env python3
"""Safely remove disposable caches and temporary files from the APGI apps tree."""

import argparse
import fnmatch
import os
import shutil
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIRS = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".hypothesis",
    ".ipynb_checkpoints",
    ".cache",
    ".tox",
    "htmlcov",
    "build",
    "dist",
    "pip-wheel-metadata",
}
SKIP_DIRS = {".git", ".venv", "venv", "env", ".env", "node_modules"}
TEMP_FILE_PATTERNS = (
    "*.pyc",
    "*.pyo",
    "*.pyd",
    "*.tmp",
    "*.temp",
    "*.swp",
    "*.swo",
    "*~",
    ".coverage",
    ".coverage.*",
    "coverage.xml",
    ".DS_Store",
    ".AppleDouble",
    "Thumbs.db",
)
GENERATED_FILES = {"c3_result.png", "dfa.png"}


def clean_project(root, dry_run=False, delete_logs=False, generated=False, quiet=False):
    """Remove known disposable items, never following symlinks or leaving root."""
    removed_dirs = 0
    removed_files = 0
    errors = 0

    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        dirnames[:] = [name for name in dirnames if name not in SKIP_DIRS]

        for name in list(dirnames):
            is_cache_dir = name in CACHE_DIRS or name.endswith(".egg-info")
            if not is_cache_dir and not (delete_logs and name == "logs"):
                continue
            path = os.path.join(dirpath, name)
            try:
                if not quiet:
                    print(f"{'Would remove' if dry_run else 'Removing'} directory: {path}")
                if not dry_run:
                    if os.path.islink(path):
                        os.unlink(path)
                    else:
                        shutil.rmtree(path)
                removed_dirs += 1
            except OSError as exc:
                print(f"Error removing directory {path}: {exc}", file=sys.stderr)
                errors += 1
            dirnames.remove(name)

        for name in filenames:
            is_temporary = any(fnmatch.fnmatch(name, pattern) for pattern in TEMP_FILE_PATTERNS)
            is_generated = generated and name in GENERATED_FILES
            if not (is_temporary or is_generated):
                continue
            path = os.path.join(dirpath, name)
            try:
                if not quiet:
                    print(f"{'Would remove' if dry_run else 'Removing'} file: {path}")
                if not dry_run:
                    os.unlink(path)
                removed_files += 1
            except OSError as exc:
                print(f"Error removing file {path}: {exc}", file=sys.stderr)
                errors += 1

    return removed_dirs, removed_files, errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="preview cleanup without deleting")
    parser.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    parser.add_argument(
        "--delete-logs",
        action="store_true",
        help="also delete app logs/ directories (recorded CSV data will be lost)",
    )
    parser.add_argument(
        "--generated",
        action="store_true",
        help="also delete generated c3_result.png and dfa.png images",
    )
    parser.add_argument("--quiet", action="store_true", help="only print the cleanup summary")
    args = parser.parse_args(argv)

    if not os.path.isdir(PROJECT_ROOT):
        print(f"Project directory not found: {PROJECT_ROOT}", file=sys.stderr)
        return 2

    if not args.dry_run and not args.yes:
        print(f"Cleanup will remove disposable files under: {PROJECT_ROOT}")
        if args.delete_logs:
            print("WARNING: this will permanently delete recorded app logs.")
        try:
            answer = input("Proceed? [y/N]: ").strip().lower()
        except EOFError:
            answer = ""
        if answer not in {"y", "yes"}:
            print("Cleanup cancelled.")
            return 1

    dirs, files, errors = clean_project(
        PROJECT_ROOT,
        dry_run=args.dry_run,
        delete_logs=args.delete_logs,
        generated=args.generated,
        quiet=args.quiet,
    )
    action = "Would remove" if args.dry_run else "Removed"
    print(f"{action}: {dirs} director{'y' if dirs == 1 else 'ies'}, {files} file(s).")
    if errors:
        print(f"Cleanup finished with {errors} error(s).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
