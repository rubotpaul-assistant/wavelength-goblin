"""Exercise the bundled snapshot through its SDK stdio entry point."""

import json
import sys

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client
from mcp.server.fastmcp.exceptions import ToolError

from wavelength_goblin import __version__
from wavelength_goblin.catalog import CATALOG
from wavelength_goblin.mcp import (
    server,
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
    assert wavelength_get_curriculum(2, 1).structuredContent == {
        "ok": True,
        "data": [
            r for r in CATALOG["curriculum"] if (r["layer_id"], r["phase_id"]) == (2, 1)
        ],
    }
    assert wavelength_get_strategies(1, 5).structuredContent == {
        "ok": True,
        "data": [
            r
            for r in CATALOG["strategies"]
            if (r["color_layer_id"], r["phase_id"]) == (1, 5)
        ],
    }
    assert wavelength_get_strategies().structuredContent == {
        "ok": True,
        "data": CATALOG["strategies"],
    }
    assert wavelength_get_curriculum(0).structuredContent == {"ok": True, "data": []}
    assert wavelength_get_curriculum(phase_id=100).isError
    assert wavelength_get_strategies(layer_id=-1).isError


@pytest.mark.asyncio
async def test_sdk_stdio_roundtrip() -> None:
    """Negotiate and read actual catalog content through the deployed protocol."""
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "wavelength_goblin.mcp"]
    )
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        assert (await client.initialize()).serverInfo.version == __version__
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
        assert (
            result.structuredContent
            == wavelength_get_strategies(1, 5).structuredContent
        )
        assert "Readjusting posture" in json.dumps(result.structuredContent)
        bad = await client.call_tool("wavelength_get_strategies", {"layer_id": True})
        assert bad.isError

        assert all(t.outputSchema for t in tools)
        assert all(t.inputSchema["additionalProperties"] is False for t in tools)
        for name, args in [
            ("wavelength_list_layers", {"unknown": 1}),
            ("wavelength_get_strategies", {"color_layer_id": 1}),
            ("wavelength_get_curriculum", {"phaseId": 2}),
        ]:
            assert (await client.call_tool(name, args)).isError

        invalid = await client.call_tool("wavelength_get_curriculum", {"layer_id": -1})
        assert invalid.isError
        assert invalid.structuredContent == {
            "ok": False,
            "error": {
                "code": "VALIDATION_ERROR",
                "field": "layer_id",
                "message": "Choose an ID from the catalog.",
            },
        }


@pytest.mark.asyncio
async def test_server_dispatch_checks_discovery_fields() -> None:
    """Keep advertised input schemas and execution in agreement."""
    tools = await server.list_tools()
    strategy = next(t for t in tools if t.name == "wavelength_get_strategies")
    assert set(strategy.inputSchema["properties"]) == {"layer_id", "phase_id"}
    with pytest.raises(ToolError, match="Unknown argument"):
        await server.call_tool(strategy.name, {"color_layer_id": 1})
    assert await server.call_tool(strategy.name, {"layer_id": 1})
