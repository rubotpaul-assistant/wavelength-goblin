"""Exercise the bundled snapshot through its SDK stdio entry point."""

import json
import sys

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client

from wavelength_goblin.catalog import CATALOG
from wavelength_goblin.mcp import (
    wavelength_get_catalog,
    wavelength_get_curriculum,
    wavelength_get_strategies,
    wavelength_list_layers,
    wavelength_list_phases,
)


def test_catalog_relationships() -> None:
    """All preserved source IDs resolve and the journal is excluded."""
    assert set(CATALOG) == {"source", "layers", "phases", "curriculum", "strategies"}
    layers = {row["id"] for row in CATALOG["layers"]}
    phases = {row["id"] for row in CATALOG["phases"]}
    for row in [*CATALOG["curriculum"], *CATALOG["strategies"]]:
        assert row["phase_id"] in phases
        assert row["layer_id"] in layers
        assert row.get("color_layer_id", 0) in layers
    assert wavelength_get_catalog()["data"] == CATALOG
    assert wavelength_list_layers()["data"] == CATALOG["layers"]
    assert wavelength_list_phases()["data"] == CATALOG["phases"]
    assert wavelength_get_curriculum(2, 1)["data"] == [
        r for r in CATALOG["curriculum"] if (r["layer_id"], r["phase_id"]) == (2, 1)
    ]
    assert wavelength_get_strategies(1, 5)["data"] == [
        r
        for r in CATALOG["strategies"]
        if (r["color_layer_id"], r["phase_id"]) == (1, 5)
    ]
    assert wavelength_get_strategies()["data"] == CATALOG["strategies"]
    assert wavelength_get_curriculum(0)["data"] == []
    assert not wavelength_get_curriculum(phase_id=100)["ok"]
    assert not wavelength_get_strategies(layer_id=-1)["ok"]


@pytest.mark.asyncio
async def test_sdk_stdio_roundtrip() -> None:
    """Negotiate and read actual catalog content through the deployed protocol."""
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "wavelength_goblin.mcp"]
    )
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert {tool.name for tool in tools} == {
            "wavelength_list_layers",
            "wavelength_list_phases",
            "wavelength_get_catalog",
            "wavelength_get_curriculum",
            "wavelength_get_strategies",
        }
        assert all(tool.annotations and tool.annotations.readOnlyHint for tool in tools)
        result = await client.call_tool(
            "wavelength_get_strategies", {"phase_id": 5, "layer_id": 1}
        )
        assert result.structuredContent == wavelength_get_strategies(1, 5)
        assert "Readjusting posture" in json.dumps(result.structuredContent)
        bad = await client.call_tool("wavelength_get_strategies", {"layer_id": True})
        assert bad.isError
