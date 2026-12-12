"""Wavelength's read-only catalog over the MCP stdio transport."""

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt

from wavelength_goblin.catalog import CATALOG, entries

server = FastMCP("wavelength-goblin", log_level="WARNING")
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


@server.tool(annotations=read)
def wavelength_get_curriculum(
    layer_id: StrictInt | None = None,
    phase_id: StrictInt | None = None,
) -> dict[str, object]:
    """Look up authored curriculum expressions by optional layer and phase."""
    return entries(CATALOG["curriculum"], "layer_id", layer_id, phase_id)


@server.tool(annotations=read)
def wavelength_get_strategies(
    layer_id: StrictInt | None = None,
    phase_id: StrictInt | None = None,
) -> dict[str, object]:
    """Look up authored self-care invitations by optional color layer and phase."""
    return entries(CATALOG["strategies"], "color_layer_id", layer_id, phase_id)


def main() -> None:
    """Serve the catalog to an MCP client over standard input and output."""
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
