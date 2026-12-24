"""Exercise the bundled snapshot through its SDK stdio entry point."""

import json
import sys
from base64 import b64decode
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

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

WRITING_TOOLS = {
    "wavelength_log_check_in",
    "wavelength_correct_check_in",
    "wavelength_delete_check_in",
}
ICON_LIMIT = 10_000
SERVER_INFO_LIMIT = 16_000
DOCKERFILE = Path(__file__).parents[1] / "Dockerfile"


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
        handshake = await client.initialize()
        assert handshake.serverInfo.version == __version__
        tools = (await client.list_tools()).tools
        # Claude's limits: one inline PNG, 64 to 128 px, under 10 KB, in a serverInfo
        # under about 16,000 characters.
        icon = (handshake.serverInfo.icons or [])[0]
        png = b64decode(icon.src.removeprefix("data:image/png;base64,"))
        assert png[1:4] == b"PNG"
        assert (int.from_bytes(png[16:20]), int.from_bytes(png[20:24])) == (128, 128)
        assert len(png) < ICON_LIMIT
        assert len(handshake.serverInfo.model_dump_json()) < SERVER_INFO_LIMIT
        assert "Wavelength Goblin" in (handshake.instructions or "")
        assert all(tool.title for tool in tools)
        assert {tool.name for tool in tools} == {
            "wavelength_list_layers",
            "wavelength_list_phases",
            "wavelength_get_catalog",
            "wavelength_get_curriculum",
            "wavelength_get_strategies",
            "wavelength_list_check_ins",
            "wavelength_list_own_strategies",
            "wavelength_show_dashboard",
            "wavelength_show_history",
        } | WRITING_TOOLS
        marks = {tool.name: tool.annotations or ToolAnnotations() for tool in tools}
        # A chat asks first before it uses one of these.
        writing = {name for name, mark in marks.items() if not mark.readOnlyHint}
        assert writing == WRITING_TOOLS
        assert {name for name, mark in marks.items() if mark.destructiveHint} == {
            "wavelength_correct_check_in",
            "wavelength_delete_check_in",
        }
        result = await client.call_tool(
            "wavelength_get_strategies", {"phase_id": 5, "layer_id": 1}
        )
        assert (
            result.structuredContent
            == wavelength_get_strategies(1, 5).structuredContent
        )
        assert "Readjusting Posture" in json.dumps(result.structuredContent)
        bad = await client.call_tool("wavelength_get_strategies", {"layer_id": True})
        assert bad.isError

        wrong_searches: tuple[dict[str, object], ...] = (
            {"limit": 201},
            {"before": "not-an-id"},
            {"dates": {"from_date": "yesterday"}},
            {"dates": {"since": "2026-01-01"}},
        )
        for wrong in wrong_searches:
            refused = await client.call_tool("wavelength_list_check_ins", wrong)
            assert refused.isError
        # Every argument is understood, and no journal is connected here.
        searches: tuple[tuple[str, dict[str, object]], ...] = (
            (
                "wavelength_list_check_ins",
                {
                    "dates": {"from_date": "2026-01-01", "to_date": "2026-01-07"},
                    "layer_id": 1,
                    "phase_id": 1,
                    "before": "00000000-0000-4000-8000-000000000001",
                    "limit": 200,
                },
            ),
            ("wavelength_list_own_strategies", {"phase_id": 1}),
        )
        for name, search in searches:
            found = await client.call_tool(name, search)
            assert found.isError
            assert found.structuredContent is not None
            assert found.structuredContent["error"]["code"] == "NOT_CONNECTED"

        entry: dict[str, object] = {"entry_id": "00000000-0000-4000-8000-000000000001"}
        writes: tuple[tuple[str, dict[str, object], str], ...] = (
            ("log", {"curriculum_id": 1, "logged_at": "2026-01-05T21:14"}, ""),
            ("log", {"strategy_id": 1}, ""),
            ("log", {"own_strategy_id": entry["entry_id"]}, ""),
            ("log", {"curriculum_id": 9999}, "VALIDATION_ERROR"),
            ("log", {}, "VALIDATION_ERROR"),
            ("correct", {**entry, "changes": {"remove": ["strategy_id"]}}, ""),
            # Null leaves a thing as it was, so this says nothing.
            (
                "correct",
                {**entry, "changes": {"strategy_id": None}},
                "VALIDATION_ERROR",
            ),
            ("correct", {**entry, "changes": {}}, "VALIDATION_ERROR"),
            ("delete", entry, ""),
        )
        for verb, arguments, code in writes:
            said = await client.call_tool(f"wavelength_{verb}_check_in", arguments)
            assert said.isError
            assert said.structuredContent is not None
            assert said.structuredContent["error"]["code"] == (code or "NOT_CONNECTED")
        unclear: tuple[dict[str, object], ...] = (
            {"feeling": "calm"},
            {"remove": ["curriculum_id"]},
            # A date alone isn't midnight.
            {"logged_at": "2026-01-05"},
            {"logged_at": 1767650400},
        )
        for changes in unclear:
            unread = await client.call_tool(
                "wavelength_correct_check_in", {**entry, "changes": changes}
            )
            assert unread.isError
            assert unread.structuredContent is None

        assert all(t.outputSchema for t in tools)
        assert all(t.inputSchema["additionalProperties"] is False for t in tools)
        for name, args in [
            ("wavelength_list_layers", {"unknown": 1}),
            ("wavelength_get_strategies", {"color_layer_id": 1}),
            ("wavelength_get_curriculum", {"phaseId": 2}),
        ]:
            assert (await client.call_tool(name, args)).isError

        bad_pages: tuple[dict[str, int], ...] = (
            {"offset": -1},
            {"limit": 0},
            {"limit": 101},
            {"limit": True},
        )
        for args in bad_pages:
            assert (await client.call_tool("wavelength_list_layers", args)).isError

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
    assert set(strategy.inputSchema["properties"]) == {
        "layer_id",
        "phase_id",
        "offset",
        "limit",
    }
    with pytest.raises(ToolError, match="Unknown argument"):
        await server.call_tool(strategy.name, {"color_layer_id": 1})
    assert await server.call_tool(strategy.name, {"layer_id": 1})


@pytest.mark.asyncio
async def test_everyone_who_may_read_gets_every_reading_tool() -> None:
    """The gateway hides a tool that is missing from its list."""
    offered = DOCKERFILE.read_text("utf-8").partition("WORKSHOP_READ_TOOLS=")[2]
    tools = {tool.name for tool in await server.list_tools()}
    assert set(offered.split()[0].split(",")) == tools - WRITING_TOOLS


def test_pages_reconstruct_the_snapshot_and_filtered_results() -> None:
    """Reassemble deterministic ID-ordered pages without loss or duplication."""
    for key in ("layers", "phases", "curriculum", "strategies"):
        rows = []
        offset = 0
        while True:
            result = wavelength_get_catalog(offset=offset, limit=50)
            data = result["data"]
            assert isinstance(data, dict)
            rows.extend(data[key])
            following = result["next_offset"]
            if following is None:
                break
            assert isinstance(following, int)
            assert following > offset
            offset = following
        assert rows == dict(CATALOG)[key]
    assert wavelength_get_catalog(offset=300)["next_offset"] is None
    page_size = 2
    assert wavelength_list_layers(limit=page_size)["next_offset"] == page_size
    assert wavelength_list_phases(offset=5, limit=2)["next_offset"] is None
    result = wavelength_get_strategies(1, 5, offset=1, limit=1).structuredContent
    assert result is not None
    assert result["next_offset"] == page_size
    assert [row["strategy"] for row in result["data"]] == ["Getting Comfy"]
