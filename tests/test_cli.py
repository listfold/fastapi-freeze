"""Tests for CLI argument parsing."""

import enum
import types
from typing import Literal

import pytest
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, JSONResponse

from fastapi_freeze._cli import main


class _Color(str, enum.Enum):
    red = "red"
    green = "green"
    blue = "blue"


def _create_test_app():
    """Create a minimal test app inline (avoids importing from tests package)."""
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body><h1>Index</h1></body></html>"

    @app.get("/widget", response_class=HTMLResponse)
    def widget(color: _Color, enabled: bool, size: Literal["sm", "md", "lg"]):
        return f"<div>{color.value} {enabled} {size}</div>"

    @app.get("/slider", response_class=HTMLResponse)
    def slider(value: int = Query(ge=1, le=10)):
        return f"<div>value={value}</div>"

    @app.get("/optional", response_class=HTMLResponse)
    def optional(tag: _Color | None = None):
        return f"<div>tag={tag}</div>"

    @app.get("/search", response_class=HTMLResponse)
    def search(q: str):
        return f"<div>search={q}</div>"

    @app.get("/api/data", response_class=JSONResponse)
    def api_data():
        return {"data": [1, 2, 3]}

    return app


def _make_fake_import(attr_name="app"):
    """Create a fake importlib.import_module that returns a test app."""

    def fake_import(name):
        mod = types.ModuleType(name)
        setattr(mod, attr_name, _create_test_app())
        fake_import.imported_module = name
        return mod

    fake_import.imported_module = None
    return fake_import


def test_parses_module_attr(monkeypatch, tmp_path):
    fake = _make_fake_import("myapp")
    monkeypatch.setattr("importlib.import_module", fake)
    out = tmp_path / "dist"
    main(["mymodule:myapp", "-o", str(out), "-q"])
    assert fake.imported_module == "mymodule"


def test_defaults_to_app_attribute(monkeypatch, tmp_path):
    fake = _make_fake_import("app")
    monkeypatch.setattr("importlib.import_module", fake)
    out = tmp_path / "dist"
    main(["mymodule", "-o", str(out), "-q"])
    assert fake.imported_module == "mymodule"


def test_quiet_flag_suppresses_output(monkeypatch, tmp_path, capsys):
    fake = _make_fake_import("app")
    monkeypatch.setattr("importlib.import_module", fake)
    out = tmp_path / "dist"
    main(["mymodule", "-o", str(out), "-q"])
    captured = capsys.readouterr()
    assert "files" not in captured.out.lower()


def test_strict_flag(monkeypatch, tmp_path):
    fake = _make_fake_import("app")
    monkeypatch.setattr("importlib.import_module", fake)
    out = tmp_path / "dist"
    with pytest.raises(ValueError, match="infinite type"):
        main(["mymodule", "-o", str(out), "-q", "--strict"])


def test_imports_app_from_current_directory(tmp_path, monkeypatch):
    import sys

    (tmp_path / "cwd_app.py").write_text(
        "from fastapi import FastAPI\n"
        "from fastapi.responses import HTMLResponse\n"
        "app = FastAPI()\n"
        "@app.get('/', response_class=HTMLResponse)\n"
        "def home():\n"
        "    return '<html><body>x</body></html>'\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delitem(sys.modules, "cwd_app", raising=False)
    main(["cwd_app:app", "-o", str(tmp_path / "dist"), "-q"])
    assert (tmp_path / "dist" / "index.html").exists()


def test_progress_shown_once_when_app_configures_logging(tmp_path, monkeypatch, capsys):
    import logging
    import sys

    (tmp_path / "logging_app.py").write_text(
        "import logging\n"
        "h = logging.StreamHandler()\n"
        "h.setLevel(logging.WARNING)\n"
        "logging.getLogger().addHandler(h)\n"
        "from fastapi import FastAPI\n"
        "from fastapi.responses import HTMLResponse\n"
        "app = FastAPI()\n"
        "@app.get('/', response_class=HTMLResponse)\n"
        "def home():\n"
        "    return '<html><body>x</body></html>'\n"
    )
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", list(root.handlers))
    monkeypatch.setattr(root, "level", root.level)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delitem(sys.modules, "logging_app", raising=False)
    main(["logging_app:app", "-o", str(tmp_path / "dist")])
    assert capsys.readouterr().err.count("Done:") == 1
    assert logging.getLogger("fastapi_freeze").handlers == []
