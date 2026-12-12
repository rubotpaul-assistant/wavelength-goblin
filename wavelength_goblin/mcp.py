"""Wavelength's read-only catalog over the MCP stdio transport."""

import json
from collections.abc import Sequence
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult, ContentBlock, TextContent, Tool, ToolAnnotations
from pydantic import StrictInt

from wavelength_goblin import __version__
from wavelength_goblin.catalog import CATALOG, entries


class CatalogServer(FastMCP[None]):
    """Reject unadvertised argument names before the SDK drops them."""

    def __init__(self) -> None:
        """Identify this application in the protocol handshake."""
        super().__init__(
            "wavelength-goblin",
            instructions="List layers and phases to identify IDs before filtering "
            "curriculum or strategies. This connector reads a catalog.",
            log_level="WARNING",
        )
        self._mcp_server.version = __version__

    async def list_tools(self) -> list[Tool]:
        """Publish the same closed argument sets enforced by call_tool."""
        tools = await super().list_tools()
        for tool in tools:
            tool.inputSchema["additionalProperties"] = False
        return tools

    async def call_tool(
        self, name: str, arguments: dict[str, object]
    ) -> Sequence[ContentBlock] | dict[str, object]:
        """Prevent an unrecognized filter from returning an unfiltered catalog."""
        for tool in await self.list_tools():
            if (
                tool.name == name
                and not arguments.keys() <= tool.inputSchema["properties"].keys()
            ):
                message = f"Unknown argument. Use the fields in {name}'s input schema."
                raise ToolError(message)
        return await super().call_tool(name, arguments)


server = CatalogServer()
CatalogResult = Annotated[CallToolResult, dict[str, object]]
read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


@server.tool(annotations=read)
def wavelength_get_catalog() -> dict[str, object]:
    """Browse the catalog and its source revision, with records ordered by ID."""
    return {"ok": True, "data": CATALOG}


@server.tool(annotations=read)
def wavelength_list_layers() -> dict[str, object]:
    """List the public layers and their stable IDs."""
    return {"ok": True, "data": CATALOG["layers"]}


@server.tool(annotations=read)
def wavelength_list_phases() -> dict[str, object]:
    """List the six named phases in source order."""
    return {"ok": True, "data": CATALOG["phases"]}


def _result(envelope: dict[str, object]) -> CallToolResult:
    return CallToolResult(
        content=[
            TextContent(type="text", text=json.dumps(envelope, ensure_ascii=False))
        ],
        structuredContent=envelope,
        isError=envelope["ok"] is False,
    )


@server.tool(annotations=read)
def wavelength_get_curriculum(
    layer_id: StrictInt | None = None,
    phase_id: StrictInt | None = None,
) -> CatalogResult:
    """Look up authored curriculum expressions by optional layer and phase."""
    return _result(entries(CATALOG["curriculum"], "layer_id", layer_id, phase_id))


@server.tool(annotations=read)
def wavelength_get_strategies(
    layer_id: StrictInt | None = None,
    phase_id: StrictInt | None = None,
) -> CatalogResult:
    """Filter by color (layer_id matches color_layer_id in results) and phase_id.

    In the catalog, 0 labels the self-care category. To browse strategies for
    every color, omit layer_id. A valid combination can have no authored rows.
    """
    return _result(entries(CATALOG["strategies"], "color_layer_id", layer_id, phase_id))


def main() -> None:
    """Serve the catalog to an MCP client over standard input and output."""
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
