"""End-to-end tests for freeze()."""

from __future__ import annotations

import pytest

from fastapi_freeze import freeze


def test_produces_correct_file_count(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    html_files = list(out.rglob("*.html"))
    assert len(html_files) == 32


def test_index_has_rewriter(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    index = (out / "index.html").read_text()
    assert "htmx:configRequest" in index
    assert "<script>" in index


def test_fragment_files_exist(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    # Check widget fragments
    widget_dir = out / "_f" / "widget"
    assert widget_dir.exists()
    assert len(list(widget_dir.glob("*.html"))) == 18
    # Check slider fragments
    slider_dir = out / "_f" / "slider"
    assert slider_dir.exists()
    assert len(list(slider_dir.glob("*.html"))) == 10


def test_fragment_content_correct(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    content = (out / "_f" / "widget" / "red_true_sm.html").read_text()
    assert "red" in content


def test_raises_on_empty_app(empty_app, tmp_path):
    out = tmp_path / "dist"
    with pytest.raises(ValueError, match="No HTML GET routes"):
        freeze(empty_app, output_dir=str(out), verbose=False)


def test_raises_on_max_exceeded(app, tmp_path):
    out = tmp_path / "dist"
    with pytest.raises(ValueError, match="exceeds max"):
        freeze(app, output_dir=str(out), max_files=5, verbose=False)


def test_skips_search_gracefully(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    # /search should not generate any fragment directory
    search_dir = out / "_f" / "search"
    assert not search_dir.exists()


def test_strict_mode_fails_on_infinite(app, tmp_path):
    out = tmp_path / "dist"
    with pytest.raises(ValueError, match="infinite type"):
        freeze(app, output_dir=str(out), strict=True, verbose=False)
