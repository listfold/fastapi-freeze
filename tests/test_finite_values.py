"""Unit tests for _finite_values with raw schema dicts."""

from __future__ import annotations

from fastapi_freeze._introspect import _finite_values


def test_bool():
    assert _finite_values({"type": "boolean"}) == ["true", "false"]


def test_enum():
    assert _finite_values({"enum": ["red", "green", "blue"]}) == [
        "red",
        "green",
        "blue",
    ]


def test_bounded_int_ge_le():
    schema = {"type": "integer", "minimum": 1, "maximum": 5}
    assert _finite_values(schema) == range(1, 6)


def test_bounded_int_gt_lt():
    schema = {"type": "integer", "exclusiveMinimum": 0, "exclusiveMaximum": 4}
    assert _finite_values(schema) == range(1, 4)


def test_bounded_int_mixed():
    schema = {"type": "integer", "minimum": 1, "exclusiveMaximum": 5}
    assert _finite_values(schema) == range(1, 5)


def test_bounded_int_multiple_of():
    schema = {"type": "integer", "minimum": 0, "maximum": 10, "multipleOf": 2}
    assert _finite_values(schema) == range(0, 11, 2)


def test_infinite_str():
    assert _finite_values({"type": "string"}) is None


def test_infinite_bare_int():
    assert _finite_values({"type": "integer"}) is None


def test_infinite_float():
    assert _finite_values({"type": "number"}) is None


def test_infinite_one_sided_bound():
    assert _finite_values({"type": "integer", "minimum": 0}) is None
    assert _finite_values({"type": "integer", "maximum": 10}) is None
