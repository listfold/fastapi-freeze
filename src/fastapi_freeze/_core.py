"""Core freeze logic: enumerate, fetch, write, verify."""

from __future__ import annotations

import itertools
import logging
import re
import shutil
from collections.abc import Callable, Iterable
from pathlib import Path

from fastapi import FastAPI
from starlette.routing import Mount, compile_path
from starlette.staticfiles import StaticFiles
from starlette.testclient import TestClient

from fastapi_freeze._introspect import (
    discover_html_routes,
    query_params,
    resolve_generators,
    route_generators,
)
from fastapi_freeze._links import broken_links
from fastapi_freeze._validate import validate_finite

logger = logging.getLogger("fastapi_freeze")

# Written into every output dir; only dirs holding it may be deleted on rebuild.
MARKER = ".fastapi-freeze"
# Path values become directory names, so no "/", "%" or other URL syntax.
_SAFE_VALUE = re.compile(r"[A-Za-z0-9_.-]+")


def _combos(route: dict) -> list[dict[str, str]]:
    """Every path-parameter dict to fetch for a route, values as strings."""
    if "urls" in route:  # from a URL generator: exactly the URLs it yielded
        return route["urls"]
    names = [p["name"] for p in route["params"]]
    return [
        dict(zip(names, map(str, combo), strict=True))
        for combo in itertools.product(*(p["values"] for p in route["params"]))
    ]


def _base_path(given: str, app_root_path: str) -> str:
    """The prefix the site is served under: "" or "/a/b", no trailing slash."""
    given = "/" + given.strip("/") if given.strip("/") else ""
    # FastAPI puts its own root_path in every request, whatever we pass
    if app_root_path and app_root_path != "/" + app_root_path.strip("/"):
        raise ValueError(f"the app's root_path {app_root_path!r} must look like /a/b")
    if given and app_root_path and given != app_root_path:
        raise ValueError(
            f"base_path {given!r} differs from the app's root_path {app_root_path!r}"
        )
    return given or app_root_path


def _url(path: str, values: dict[str, str]) -> str:
    """Fill a route path's parameters, refusing values that are not one segment."""
    for name, value in values.items():
        # "." and ".." pass the allowlist but would walk up the output tree
        if not _SAFE_VALUE.fullmatch(value) or set(value) == {"."}:
            raise ValueError(
                f"{path}: value {value!r} of '{name}' cannot be a path segment. "
                "Use only letters, digits, '_', '.' and '-', and not '.' or '..'."
            )
    return path.format(**values)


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


def freeze(
    app: FastAPI,
    output_dir: str = "dist",
    static_dir: str | None = None,
    max_files: int = 20_000,
    strict: bool = False,
    url_generators: dict[str, Callable[[], Iterable[dict[str, str]]]] | None = None,
    base_path: str = "",
) -> None:
    """Freeze a FastAPI app's HTML GET routes into a static site.

    Each URL is written to <url path>/index.html, so a static host serves
    it at the same URL as the live app. Only path parameters are frozen.

    Progress is logged at INFO to the "fastapi_freeze" logger; configure
    logging to see it (the CLI does).

    Args:
        app: The FastAPI application instance.
        output_dir: Directory to write static files to.
        static_dir: Path to static assets to copy (auto-detected if None).
        max_files: Maximum allowed files before refusing to build.
        strict: If True, fail on routes with query or infinite params, and
            on links in frozen pages that have no frozen file.
        url_generators: Optional dict mapping route paths to generator functions.
            Each generator yields dicts of path params (one dict per URL to freeze).
            Generators run inside the TestClient context (after lifespan), so the
            database and other startup resources are available. Prefer
            marking the route with @freeze_values, which the CLI also finds;
            use this for routes you cannot decorate.
        base_path: URL prefix the site is served under, e.g. "/repo" for a
            GitHub Pages project site. Links built with url_for(...).path get
            it; files are still written at their route paths. Empty means
            the app's own root_path, if it sets one.
    """
    base = _base_path(base_path, app.root_path)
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
    # GitHub Pages runs Jekyll, which drops paths that start with "_".
    (out / ".nojekyll").touch()

    # Discover routes from OpenAPI (query and infinite params skipped)
    generators = route_generators(app)
    # Same spelling as OpenAPI and route_generators: "/x/{n}" for "/x/{n:int}"
    given = {compile_path(p)[1]: g for p, g in (url_generators or {}).items()}
    if both := generators.keys() & given.keys():
        raise ValueError(
            f"{sorted(both)} have a URL generator from both "
            "freeze_values and url_generators"
        )
    generators |= given
    for path in list(generators):
        if names := query_params(app, path):
            # An optional one would be frozen silently at its default
            msg = f"Skipping {path}: query parameters {names} cannot be frozen"
            if strict:
                raise ValueError(msg)
            logger.warning(msg)
            del generators[path]
    routes = discover_html_routes(app, strict=strict, skip=generators)

    # Fetch every URL. TestClient runs the lifespan (DB connects, etc.)
    files_written = 0
    written: list[str] = []  # URLs, for the link check
    # As uvicorn --root-path does: the prefix is in root_path and in the path
    with TestClient(app, root_path=base) as client:
        # Resolve URL generators after lifespan, so the DB is available.
        # Same pattern as Frozen-Flask's @freezer.register_generator.
        if generators:
            routes.extend(resolve_generators(generators))

        if not routes:
            raise ValueError("No HTML GET routes found in the app.")

        total_expected = validate_finite(routes, max_files=max_files)
        for route in routes:
            path = route["path"]
            if route["params"] and not path.endswith("/"):
                logger.warning(
                    "%s has no trailing slash: a static host serves its files at "
                    "<url>/, so declare it as %s/ to keep live and static URLs equal",
                    path,
                    path,
                )
            combos = _combos(route)
            if not combos:
                logger.warning("Skipping %s: a parameter has no values", path)
                continue
            for values in combos:
                url = _url(path, values)
                # Not followed: a redirect would put its target's HTML under
                # the wrong path. raise_for_status() raises on 3xx too.
                resp = client.get(base + url, follow_redirects=False)
                resp.raise_for_status()
                dest = out / url.strip("/") / "index.html"
                if dest.exists():
                    raise ValueError(
                        f"{url}: output file already exists (two routes, or "
                        "values that differ only in case on a case-insensitive disk)"
                    )
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(resp.text)
                files_written += 1
                written.append(url)
            logger.info("  %s  -> %d files", path, len(combos))

    # Copy static assets
    mounts = {"static": static_dir} if static_dir else _static_mounts(app)
    for rel, src in mounts.items():
        dest = out / rel
        if dest.exists():
            logger.warning("Static mount %s overwrites frozen files in %s/", src, rel)
        shutil.copytree(src, dest, dirs_exist_ok=True)
        static_count = sum(1 for f in dest.rglob("*") if f.is_file())
        logger.info("  %s/  -> %d files", rel, static_count)

    # Completeness check: one file for each enumerated URL
    if files_written != total_expected:
        raise RuntimeError(
            f"Completeness check failed: wrote {files_written} files, "
            f"expected {total_expected}"
        )

    # A link with no frozen file works on the live app and 404s on the host
    if broken := broken_links(out, written, base):
        lines = [
            f"{target} (linked from {pages[0]}"
            + (f" and {len(pages) - 1} more)" if len(pages) > 1 else ")")
            for target, pages in broken.items()
        ]
        if strict:
            more = f"\n  ... and {len(lines) - 20} more" if len(lines) > 20 else ""
            raise ValueError(
                "Links with no frozen file:\n  " + "\n  ".join(lines[:20]) + more
            )
        for line in lines:
            logger.warning("Broken link: %s", line)

    logger.info("\nDone: %d HTML files written to %s/", files_written, out)
