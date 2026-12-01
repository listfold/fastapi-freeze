"""Core freeze logic: enumerate, fetch, write, verify."""

from __future__ import annotations

import itertools
import logging
import re
import shutil
from collections.abc import Callable, Iterable
from pathlib import Path

from fastapi import FastAPI
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles
from starlette.testclient import TestClient

from fastapi_freeze._introspect import (
    discover_html_routes,
    resolve_generators,
    route_generators,
)
from fastapi_freeze._rewriter import SEP, fragment_subpath, generate_rewriter_script
from fastapi_freeze._validate import validate_finite

logger = logging.getLogger("fastapi_freeze")

# Written into every output dir; only dirs holding it may be deleted on rebuild.
MARKER = ".fastapi-freeze"
# Query values become file names and URL path segments. SEP is excluded, so
# two different value tuples can never produce the same file name.
_SAFE_VALUE = re.compile(r"[A-Za-z0-9_.-]+")
_BODY_END = re.compile(r"</body\s*>", re.IGNORECASE)


def _combos(route: dict) -> list[dict[str, str]]:
    """Every query dict to fetch for a route, values as strings."""
    if "urls" in route:  # from a URL generator: exactly the URLs it yielded
        return route["urls"]
    names = [p["name"] for p in route["params"]]
    return [
        dict(zip(names, map(str, combo), strict=True))
        for combo in itertools.product(*(p["values"] for p in route["params"]))
    ]


def _inject(html: str, script: str) -> str:
    """Put the script before the last </body>, any case; else at the end."""
    # Search the original string: lower() can change its length (e.g. "İ").
    ends = list(_BODY_END.finditer(html))
    if not ends:
        return html + script
    i = ends[-1].start()
    return html[:i] + script + "\n" + html[i:]


def _static_mounts(app: FastAPI) -> dict[str, str]:
    """Output subdirectory -> source directory for each StaticFiles mount."""
    mounts = {}
    for route in app.routes:
        if isinstance(route, Mount) and isinstance(route.app, StaticFiles):
            if route.path in ("", "/"):
                logger.warning("Skipping static mount at /: it would overwrite pages")
            elif route.app.directory:
                mounts[route.path.strip("/")] = str(route.app.directory)
            else:
                logger.warning("Skipping static mount at %s: no directory", route.path)
    return mounts


def _filename(path: str, query: dict[str, str]) -> str:
    for name, value in query.items():
        if not _SAFE_VALUE.fullmatch(value):
            raise ValueError(
                f"{path}: value {value!r} of '{name}' cannot be a file name. "
                "Use only letters, digits, '_', '.' and '-'."
            )
    return SEP.join(query.values()) + ".html"


def _is_full_page(html: str) -> bool:
    """Detect whether a response is a full HTML page vs an HTMX fragment."""
    lower = html[:500].lower()
    return "<!doctype" in lower or "<html" in lower or "<body" in lower


def freeze(
    app: FastAPI,
    output_dir: str = "dist",
    static_dir: str | None = None,
    max_files: int = 20_000,
    strict: bool = False,
    url_generators: dict[str, Callable[[], Iterable[dict[str, str]]]] | None = None,
) -> None:
    """Freeze a FastAPI+HTMX app into a static site.

    Progress is logged at INFO to the "fastapi_freeze" logger; configure
    logging to see it (the CLI does).

    Args:
        app: The FastAPI application instance.
        output_dir: Directory to write static files to.
        static_dir: Path to static assets to copy (auto-detected if None).
        max_files: Maximum allowed files before refusing to build.
        strict: If True, fail on routes with infinite params.
        url_generators: Optional dict mapping route paths to generator functions.
            Each generator yields dicts of query params (one dict per URL to freeze).
            Generators run inside the TestClient context (after lifespan), so the
            database and other startup resources are available. Prefer
            marking the route with @freeze_values, which the CLI also finds;
            use this for routes you cannot decorate.
    """
    out = Path(output_dir)
    if out.exists() and any(out.iterdir()) and not (out / MARKER).exists():
        raise ValueError(
            f"{out} is not empty and was not made by fastapi-freeze; "
            "refusing to delete it. Choose an empty or new output directory, "
            "or delete it yourself if it is output from an older fastapi-freeze."
        )
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / MARKER).touch()
    # GitHub Pages runs Jekyll, which would drop the _f/ directory.
    (out / ".nojekyll").touch()

    # Discover routes from OpenAPI (infinite params skipped)
    generators = route_generators(app)
    if both := generators.keys() & (url_generators or {}).keys():
        raise ValueError(
            f"{sorted(both)} have a URL generator from both "
            "freeze_values and url_generators"
        )
    generators |= url_generators or {}
    routes = discover_html_routes(app, strict=strict, skip=generators)

    # Fetch all combinations — TestClient triggers lifespan (DB connects, etc.)
    files_written = 0
    with TestClient(app) as client:
        # Resolve URL generators after lifespan — DB and other resources available.
        # Same pattern as Frozen-Flask's @freezer.register_generator.
        if generators:
            routes.extend(resolve_generators(generators))

        if not routes:
            raise ValueError("No HTML GET routes found in the app.")

        total_expected = validate_finite(routes, max_files=max_files)
        # Full pages are written after the loop, once the rewriter is known.
        pages: dict[str, str] = {}
        plain_pages: set[str] = set()  # full pages with no params: not rewritten
        for route in routes:
            path = route["path"]
            params = route["params"]

            # Routes with no params: fetch once, detect full page vs fragment
            if not params:
                resp = client.get(path)
                resp.raise_for_status()

                if _is_full_page(resp.text):
                    pages[path] = resp.text
                    plain_pages.add(path)
                else:
                    # Fragment route with no params
                    segment = fragment_subpath(path) or "index"
                    frag_dir = out / "_f" / segment
                    frag_dir.mkdir(parents=True, exist_ok=True)
                    (frag_dir / "index.html").write_text(resp.text)
                    files_written += 1
                    logger.info("  %s  -> _f/%s/index.html", path, segment)
                continue

            # Routes with params: check if full page, write index.html if so
            combos = _combos(route)
            if not combos:
                logger.warning("Skipping %s: a parameter has no values", path)
                continue
            resp = client.get(path, params=combos[0])
            if _is_full_page(resp.text):
                # Full-page route with params: write default-params version
                # as {path}/index.html for direct browser navigation
                default_resp = client.get(path)
                if not default_resp.is_success:
                    logger.warning(
                        "  %s without parameters returned %d; no %s/index.html written",
                        path,
                        default_resp.status_code,
                        path.lstrip("/"),
                    )
                else:
                    pages[path] = default_resp.text

            # Write all param combinations to _f/
            segment = fragment_subpath(path)
            frag_dir = out / "_f" / segment
            frag_dir.mkdir(parents=True, exist_ok=True)

            defaults = {p["name"]: p.get("default") for p in params}
            for combo in combos:
                filename = _filename(path, combo)
                # Match browser behavior: an unchecked checkbox is omitted
                query = {
                    k: v
                    for k, v in combo.items()
                    if not (defaults.get(k) is False and v == "false")
                }
                resp = client.get(path, params=query)
                resp.raise_for_status()
                (frag_dir / filename).write_text(resp.text)
                files_written += 1

            logger.info("  %s  -> %d files in _f/%s/", path, len(combos), segment)

    # A plain page is served at its own path, so HTMX requests to it must
    # not be rewritten to _f/.
    rewriter = generate_rewriter_script(
        [r for r in routes if r["path"] not in plain_pages]
    )
    for path, html in pages.items():
        page_dir = out / path.strip("/")
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(_inject(html, rewriter))
        files_written += 1
        logger.info("  %s  -> %s", path, (page_dir / "index.html").relative_to(out))

    # Copy static assets
    mounts = {"static": static_dir} if static_dir else _static_mounts(app)
    for rel, src in mounts.items():
        dest = out / rel
        if dest.exists():
            logger.warning("Static mount %s overwrites frozen files in %s/", src, rel)
        shutil.copytree(src, dest, dirs_exist_ok=True)
        static_count = sum(1 for f in dest.rglob("*") if f.is_file())
        logger.info("  %s/  -> %d files", rel, static_count)

    # Completeness check — full-page routes with params produce an extra
    # index.html beyond the _f/ fragments, so files_written >= total_expected.
    if files_written < total_expected:
        raise RuntimeError(
            f"Completeness check failed: wrote {files_written} files, "
            f"expected at least {total_expected}"
        )

    logger.info("\nDone: %d HTML files written to %s/", files_written, out)
