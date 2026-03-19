"""Core freeze logic: enumerate, fetch, write, verify."""

from __future__ import annotations

import itertools
import logging
import shutil
from pathlib import Path

from fastapi import FastAPI
from starlette.testclient import TestClient

from fastapi_freeze._introspect import discover_html_routes
from fastapi_freeze._rewriter import generate_rewriter_script
from fastapi_freeze._validate import validate_finite

logger = logging.getLogger("fastapi_freeze")


def freeze(
    app: FastAPI,
    output_dir: str = "dist",
    static_dir: str | None = None,
    max_files: int = 100_000,
    strict: bool = False,
    verbose: bool = True,
) -> None:
    """Freeze a FastAPI+HTMX app into a static site.

    Args:
        app: The FastAPI application instance.
        output_dir: Directory to write static files to.
        static_dir: Path to static assets to copy (auto-detected if None).
        max_files: Maximum allowed files before refusing to build.
        strict: If True, fail on routes with infinite params.
        verbose: If True, log progress to the fastapi_freeze logger.
    """
    if verbose:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

    out = Path(output_dir)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    # Discover and validate
    routes = discover_html_routes(app, strict=strict)
    if not routes:
        raise ValueError("No HTML GET routes found in the app.")

    total_expected = validate_finite(routes, max_files=max_files)

    # Generate rewriter script
    rewriter = generate_rewriter_script(routes)

    # Fetch all combinations
    files_written = 0
    with TestClient(app) as client:
        for route in routes:
            path = route["path"]
            params = route["params"]

            if path == "/":
                # Fetch index and inject rewriter script
                resp = client.get("/")
                resp.raise_for_status()
                html = resp.text
                html = html.replace("</body>", f"{rewriter}\n</body>")
                (out / "index.html").write_text(html)
                files_written += 1
                logger.info("  /  -> index.html")
                continue

            # Compute all parameter combinations
            segment = path.rsplit("/", 1)[-1]
            frag_dir = out / "_f" / segment
            frag_dir.mkdir(parents=True, exist_ok=True)

            value_lists = [p["values"] for p in params]
            combos = list(itertools.product(*value_lists))

            for combo in combos:
                query: dict[str, str] = {}
                key_parts = []
                for p, val in zip(params, combo, strict=True):
                    # Match browser behavior: omit checkbox when false
                    if p.get("default") is False and val == "false":
                        pass  # omit from query string
                    elif p.get("default") is True and val == "true":
                        query[p["name"]] = val
                    else:
                        query[p["name"]] = val
                    key_parts.append(val)

                resp = client.get(path, params=query)
                resp.raise_for_status()

                filename = "_".join(key_parts) + ".html"
                (frag_dir / filename).write_text(resp.text)
                files_written += 1

            logger.info("  %s  -> %d files in _f/%s/", path, len(combos), segment)

    # Copy static assets
    if static_dir is None:
        # Auto-detect from FastAPI mounted paths
        static_src = None
        for route in app.routes:
            if hasattr(route, "path") and hasattr(route, "app"):
                if route.path == "/static":  # type: ignore[union-attr]
                    static_src = route.app.directory  # type: ignore[union-attr]
                    break
    else:
        static_src = static_dir

    if static_src:
        dest = out / "static"
        shutil.copytree(static_src, dest, dirs_exist_ok=True)
        static_count = sum(1 for f in dest.rglob("*") if f.is_file())
        logger.info("  static/  -> %d files", static_count)

    # Completeness check
    if files_written != total_expected:
        raise RuntimeError(
            f"Completeness check failed: wrote {files_written} files, "
            f"expected {total_expected}"
        )

    logger.info("\nDone: %d HTML files written to %s/", files_written, out)
