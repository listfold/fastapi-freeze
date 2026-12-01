"""Find links in frozen pages that have no frozen file."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

# Read from these attributes. Not srcset (needs its own parser), not form
# action (a GET form adds a query string), not hx-post etc. (never frozen).
_ATTRS = {"href", "src", "hx-get", "data-hx-get"}


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls: list[str] = []

    def handle_starttag(self, tag, attrs):
        # <script> bodies are never parsed as attributes, so JS strings are ignored
        self.urls += [v for k, v in attrs if k in _ATTRS and v]


def _is_broken(out: Path, base: str, page_url: str, value: str) -> bool:
    value = value.strip()
    if not value or value.startswith("#"):
        return False
    parts = urlsplit(urljoin(base + page_url, value))
    if parts.netloc == "testserver":
        return True  # url_for(...) without .path: the build host's URL
    if parts.scheme or parts.netloc:  # external, //cdn, mailto:, data:, ...
        return False
    path = parts.path
    if base:
        # Served under the prefix, so a link without it 404s on the host
        if path != base and not path.startswith(base + "/"):
            return True
        path = path[len(base) :] or "/"
    target = out / unquote(path).lstrip("/")
    # urljoin drops dot segments before decoding, so "/%2e%2e/" can still escape
    if not target.resolve().is_relative_to(out.resolve()):
        return True
    if not path.endswith("/") and target.is_file():
        return False  # a static file; ?v=3 cache busting is fine
    if (target / "index.html").is_file():
        # A static host ignores the query string and serves the default page
        return bool(parts.query)
    return True


def broken_links(out: Path, pages: list[str], base: str = "") -> dict[str, list[str]]:
    """Broken link target -> the frozen page URLs that link to it.

    `pages` are route paths; `base` is the prefix the site is served under.
    """
    broken: dict[str, list[str]] = {}
    for page_url in pages:
        collector = _Collector()
        collector.feed((out / page_url.strip("/") / "index.html").read_text())
        for value in dict.fromkeys(collector.urls):
            if _is_broken(out, base, page_url, value):
                target = urljoin(base + page_url, value.strip()).split("#")[0]
                if page_url not in broken.setdefault(target, []):
                    broken[target].append(page_url)
    return broken
