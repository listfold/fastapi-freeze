"""Tests for $ref resolution, anyOf null-skipping, default preservation."""

from __future__ import annotations

from fastapi_freeze._introspect import _resolve_schema


def test_ref_resolution():
    spec = {
        "components": {
            "schemas": {"Color": {"type": "string", "enum": ["red", "green", "blue"]}}
        }
    }
    schema = {"$ref": "#/components/schemas/Color"}
    resolved = _resolve_schema(schema, spec)
    assert resolved == {"type": "string", "enum": ["red", "green", "blue"]}


def test_anyof_null_skipping():
    spec = {}
    schema = {
        "anyOf": [
            {"type": "string", "enum": ["a", "b"]},
            {"type": "null"},
        ]
    }
    resolved = _resolve_schema(schema, spec)
    assert resolved == {"type": "string", "enum": ["a", "b"]}


def test_anyof_default_preservation():
    spec = {}
    schema = {
        "anyOf": [
            {"type": "string", "enum": ["a", "b"]},
            {"type": "null"},
        ],
        "default": "a",
    }
    resolved = _resolve_schema(schema, spec)
    assert resolved["default"] == "a"
    assert resolved["enum"] == ["a", "b"]


def test_nested_ref_in_anyof():
    spec = {
        "components": {
            "schemas": {"Color": {"type": "string", "enum": ["red", "green", "blue"]}}
        }
    }
    schema = {
        "anyOf": [
            {"$ref": "#/components/schemas/Color"},
            {"type": "null"},
        ]
    }
    resolved = _resolve_schema(schema, spec)
    assert resolved == {"type": "string", "enum": ["red", "green", "blue"]}
