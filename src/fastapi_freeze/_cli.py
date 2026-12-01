"""CLI entry point for fastapi-freeze."""

from __future__ import annotations

import argparse
import importlib
import logging
import os
import sys


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="fastapi-freeze",
        description="Freeze a finite FastAPI app into a static site.",
    )
    parser.add_argument(
        "app",
        help="Application to freeze in module:attribute format (e.g. myapp.main:app)",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default="dist",
        help="Directory to write static files to (default: dist)",
    )
    parser.add_argument(
        "--static-dir",
        default=None,
        help="Path to static assets (auto-detected if omitted)",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        default=20_000,
        help=(
            "Maximum HTML files to write (default: 20000, the Cloudflare Pages "
            "free-plan limit; static assets are not counted)"
        ),
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help=(
            "Fail if any HTML route has query or infinite params, or a "
            "frozen page links to a URL with no frozen file"
        ),
    )
    parser.add_argument(
        "--base-path",
        default="",
        help=(
            "URL prefix the site is served under, e.g. /repo for a GitHub "
            "Pages project site (default: none)"
        ),
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress progress output",
    )
    args = parser.parse_args(argv)

    # Parse module:attribute
    if ":" in args.app:
        module_path, attr_name = args.app.rsplit(":", 1)
    else:
        module_path = args.app
        attr_name = "app"

    # Import the app; like uvicorn, look in the current directory first
    sys.path.insert(0, os.getcwd())
    try:
        module = importlib.import_module(module_path)
    except ImportError as e:
        print(f"Error: Could not import '{module_path}': {e}", file=sys.stderr)
        sys.exit(1)

    app = getattr(module, attr_name, None)
    if app is None:
        print(
            f"Error: Module '{module_path}' has no attribute '{attr_name}'",
            file=sys.stderr,
        )
        sys.exit(1)

    from fastapi_freeze._core import freeze

    # Own handler, not basicConfig: the app may already have configured
    # logging on import, which would make basicConfig a no-op.
    log = logging.getLogger("fastapi_freeze")
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    old_level = log.level
    log.setLevel(logging.WARNING if args.quiet else logging.INFO)
    if not args.quiet:
        log.addHandler(handler)
        log.propagate = False  # don't print each line again via the app's root handler
    try:
        freeze(
            app,
            output_dir=args.output_dir,
            static_dir=args.static_dir,
            max_files=args.max_files,
            strict=args.strict,
            base_path=args.base_path,
        )
    finally:
        log.removeHandler(handler)
        log.propagate = True
        log.setLevel(old_level)
