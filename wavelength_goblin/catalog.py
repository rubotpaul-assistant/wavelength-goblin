"""Read-only projection of the versioned WavelengthWatch catalog."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import TypedDict


class Catalog(TypedDict):
    """Typed collections in the published snapshot."""

    source: dict[str, object]
    layers: list[dict[str, object]]
    phases: list[dict[str, object]]
    curriculum: list[dict[str, object]]
    strategies: list[dict[str, object]]


class Bundle(Catalog):
    """What scripts/python/build-catalog.py writes."""

    retired_strategies: list[dict[str, object]]
    fingerprint: str


def load_bundle() -> Bundle:
    """Load the bundled, immutable word list without a network connection."""
    raw = files("wavelength_goblin").joinpath("catalog.json").read_text("utf-8")
    bundle: Bundle = json.loads(raw)
    return bundle


BUNDLE = load_bundle()
CATALOG: Catalog = {
    "source": BUNDLE["source"],
    "layers": BUNDLE["layers"],
    "phases": BUNDLE["phases"],
    "curriculum": BUNDLE["curriculum"],
    "strategies": BUNDLE["strategies"],
}
# Never suggested. A past check-in can still name one.
RETIRED_STRATEGIES = BUNDLE["retired_strategies"]


def page(
    rows: list[dict[str, object]], offset: int, limit: int | None
) -> dict[str, object]:
    """Slice one snapshot collection in source ID order after filtering."""
    if limit is None and offset == 0:
        return {"ok": True, "data": rows}
    end = len(rows) if limit is None else offset + limit
    return {
        "ok": True,
        "data": rows[offset:end],
        "next_offset": end if end < len(rows) else None,
    }


def unknown_id(layer_id: int | None, phase_id: int | None) -> dict[str, object] | None:
    """Return an error that names the ID that isn't in the catalog, if one isn't."""
    for selected, options, field in (
        (layer_id, CATALOG["layers"], "layer_id"),
        (phase_id, CATALOG["phases"], "phase_id"),
    ):
        if selected is not None and all(row["id"] != selected for row in options):
            return {
                "ok": False,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "field": field,
                    "message": "Choose an ID from the catalog.",
                },
            }
    return None


def entries(
    rows: list[dict[str, object]],
    layer_key: str,
    layer_id: int | None,
    phase_id: int | None,
    window: tuple[int, int | None],
) -> dict[str, object]:
    """Return matching rows in snapshot order, validating both public IDs."""
    problem = unknown_id(layer_id, phase_id)
    if problem is not None:
        return problem
    result = [
        row
        for row in rows
        if (layer_id is None or row[layer_key] == layer_id)
        and (phase_id is None or row["phase_id"] == phase_id)
    ]
    return page(result, *window)
