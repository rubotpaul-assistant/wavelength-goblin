"""Wavelength's read-only catalog over the MCP stdio transport."""

import json
from collections.abc import Sequence
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult, ContentBlock, TextContent, Tool, ToolAnnotations
from pydantic import Field, StrictInt

from wavelength_goblin import __version__
from wavelength_goblin.catalog import CATALOG, entries, page
from wavelength_goblin.dashboard import (
    DESCRIPTION,
    PAGE_META,
    PAGE_TYPE,
    PAGE_URI,
    TOOL_META,
    dashboard,
    page_html,
    summary,
)
from wavelength_goblin.identity import ICONS, INSTRUCTIONS, WEBSITE_URL


class CatalogServer(FastMCP[None]):
    """Reject unadvertised argument names before the SDK drops them."""

    def __init__(self) -> None:
        """Identify this application in the protocol handshake."""
        super().__init__(
            "wavelength-goblin",
            instructions=INSTRUCTIONS,
            website_url=WEBSITE_URL,
            icons=ICONS,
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
Offset = Annotated[int, Field(ge=0, strict=True)]
Limit = Annotated[int, Field(ge=1, le=100, strict=True)]
CatalogResult = Annotated[CallToolResult, dict[str, object]]
read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


@server.tool(title="Browse the whole catalog", annotations=read)
def wavelength_get_catalog(
    offset: Offset = 0, limit: Limit | None = None
) -> dict[str, object]:
    """Browse the source revision and all collections in ID order.

    Set limit to page each collection at the same offset. Continue until
    next_offset is null. Omit pagination to request the full snapshot.
    """
    if not offset and limit is None:
        return {"ok": True, "data": CATALOG}
    collections = {
        "layers": CATALOG["layers"],
        "phases": CATALOG["phases"],
        "curriculum": CATALOG["curriculum"],
        "strategies": CATALOG["strategies"],
    }
    size = max(map(len, collections.values()))
    end = size if limit is None else offset + limit
    return {
        "ok": True,
        "data": {
            "source": CATALOG["source"],
            **{key: rows[offset:end] for key, rows in collections.items()},
        },
        "next_offset": end if end < size else None,
    }


@server.tool(title="List layers", annotations=read)
def wavelength_list_layers(
    offset: Offset = 0, limit: Limit | None = None
) -> dict[str, object]:
    """List the public layers and their stable IDs."""
    return page(CATALOG["layers"], offset, limit)


@server.tool(title="List phases", annotations=read)
def wavelength_list_phases(
    offset: Offset = 0, limit: Limit | None = None
) -> dict[str, object]:
    """List the six named phases in source order."""
    return page(CATALOG["phases"], offset, limit)


def _result(envelope: dict[str, object]) -> CallToolResult:
    return CallToolResult(
        content=[
            TextContent(type="text", text=json.dumps(envelope, ensure_ascii=False))
        ],
        structuredContent=envelope,
        isError=envelope["ok"] is False,
    )


@server.tool(title="Look up curriculum", annotations=read)
def wavelength_get_curriculum(
    layer_id: StrictInt | None = None,
    phase_id: StrictInt | None = None,
    offset: Offset = 0,
    limit: Limit | None = None,
) -> CatalogResult:
    """Look up authored curriculum expressions by optional layer and phase."""
    return _result(
        entries(CATALOG["curriculum"], "layer_id", layer_id, phase_id, (offset, limit))
    )


@server.tool(title="Look up self-care strategies", annotations=read)
def wavelength_get_strategies(
    layer_id: StrictInt | None = None,
    phase_id: StrictInt | None = None,
    offset: Offset = 0,
    limit: Limit | None = None,
) -> CatalogResult:
    """Filter by color (layer_id matches color_layer_id in results) and phase_id.

    In the catalog, 0 labels the self-care category. To browse strategies for
    every color, omit layer_id. A valid combination can have no authored rows.
    """
    return _result(
        entries(
            CATALOG["strategies"], "color_layer_id", layer_id, phase_id, (offset, limit)
        )
    )


@server.resource(
    PAGE_URI,
    name="wavelength-dashboard",
    title="Wavelength dashboard",
    mime_type=PAGE_TYPE,
    meta=PAGE_META,
)
def wavelength_dashboard_page() -> str:
    """Draw the card that wavelength_show_dashboard returns."""
    return page_html()


@server.tool(
    title="Show the dashboard",
    description=DESCRIPTION,
    annotations=read,
    meta=TOOL_META,
)
def wavelength_show_dashboard(phase_id: StrictInt = 1) -> CatalogResult:
    """Return one phase for the page to draw."""
    data = dashboard(phase_id)
    if data is None:
        return _result(entries([], "layer_id", None, phase_id, (0, None)))
    return CallToolResult(
        content=[TextContent(type="text", text=summary(phase_id))],
        structuredContent=data,
    )


def main() -> None:
    """Serve the catalog to an MCP client over standard input and output."""
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
