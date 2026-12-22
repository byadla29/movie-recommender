"""The generated API contract is internally consistent."""

from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI


def _refs(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                yield value
            else:
                yield from _refs(value)
    elif isinstance(node, list):
        for item in node:
            yield from _refs(item)


def test_every_ref_points_to_a_defined_schema(app: FastAPI) -> None:
    spec = app.openapi()
    defined = {f"#/components/schemas/{name}" for name in spec["components"]["schemas"]}

    refs = set(_refs(spec))

    assert "#/components/schemas/Problem" in refs
    assert refs <= defined, refs - defined


def test_catalog_reads_are_public_and_documented(app: FastAPI) -> None:
    paths = app.openapi()["paths"]

    assert set(paths) >= {
        "/v1/movies/{movie_id}",
        "/v1/movies/batch-get",
        "/v1/genres",
        "/v1/languages",
    }
    for operations in paths.values():
        for operation in operations.values():
            assert "security" not in operation  # public metadata, no login needed
    assert "404" in paths["/v1/movies/{movie_id}"]["get"]["responses"]
