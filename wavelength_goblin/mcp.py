"""Wavelength's catalog, and someone's own journal, over MCP on stdio."""

import json
import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult, ContentBlock, TextContent, Tool, ToolAnnotations
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt

from wavelength_goblin import __version__, logbook
from wavelength_goblin.catalog import CATALOG, entries, page
from wavelength_goblin.dashboard import (
    DESCRIPTION,
    HISTORY_META,
    PAGE_META,
    PAGE_TYPE,
    PAGE_URI,
    TOOL_META,
    dashboard,
    page_html,
    summary,
)
from wavelength_goblin.identity import ICONS, INSTRUCTIONS, WEBSITE_URL
from wavelength_goblin.journal import (
    Search,
    list_check_ins,
    list_own_strategies,
    read_history,
)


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
HistoryDays = Annotated[int, Field(ge=7, le=730, strict=True)]
JournalLimit = Annotated[int, Field(ge=1, le=200, strict=True)]
CatalogResult = Annotated[CallToolResult, dict[str, object]]


class Dates(BaseModel):
    """A stretch of whole days. Leave one out for no limit on that side."""

    model_config = ConfigDict(extra="forbid")

    from_date: date | None = None
    to_date: date | None = None


def _with_a_time(said: object) -> object:
    """Refuse a date alone, which would mean midnight, and a bare number."""
    if said is not None and not re.match(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d", str(said)):
        message = "Give the date and the time, like 2026-01-05T21:14-08:00."
        raise ValueError(message)
    return said


LoggedAt = Annotated[datetime, BeforeValidator(_with_a_time)]
Removable = Literal["second_curriculum_id", "strategy_id"]


class Changes(BaseModel):
    """What to change. What is left out or null stays as it was."""

    model_config = ConfigDict(extra="forbid")

    curriculum_id: StrictInt | None = None
    second_curriculum_id: StrictInt | None = None
    strategy_id: StrictInt | None = None
    own_strategy_id: UUID | None = None
    logged_at: LoggedAt | None = None
    remove: frozenset[Removable] = Field(
        default=frozenset(),
        description="Name what to take off the check-in. strategy_id takes off their "
        "own strategy too.",
    )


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


@server.tool(title="List your check-ins", annotations=read)
def wavelength_list_check_ins(
    dates: Dates | None = None,
    layer_id: StrictInt | None = None,
    phase_id: StrictInt | None = None,
    before: UUID | None = None,
    limit: JournalLimit = 50,
) -> CatalogResult:
    """List the person's own check-ins from their WavelengthWatch journal.

    Newest first, in words: when each was logged on their own clock, how they felt,
    with its mode, phase and dosage, what they did about it, and whether it was
    logged with the watch or the goblin. dates takes from_date, to_date or both, as
    whole local days that are included. A mode is a layer's color. layer_id and
    phase_id match either feeling. For the next page, give next_before as before and
    keep the filters, until it is null. An error means the journal couldn't be read,
    never that it is empty. Pass on what a note says.
    """
    days = dates or Dates()
    return _result(
        list_check_ins(
            Search(
                from_date=days.from_date,
                to_date=days.to_date,
                layer_id=layer_id,
                phase_id=phase_id,
                limit=limit,
                before=None if before is None else str(before),
            )
        )
    )


@server.tool(title="List your own strategies", annotations=read)
def wavelength_list_own_strategies(phase_id: StrictInt | None = None) -> CatalogResult:
    """List the self-care strategies the person added or kept on their watch.

    These are only theirs, so offer them beside wavelength_get_strategies. To log one,
    give its own_strategy_id. A mode is a layer's color. They add, rename and remove
    them on the watch, and it sends them when it syncs, so one may be missing here. An
    error means the journal couldn't be read, never that they have none.
    """
    return _result(list_own_strategies(phase_id))


add = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
change = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)


@server.tool(title="Log a check-in", annotations=add)
def wavelength_log_check_in(
    curriculum_id: StrictInt | None = None,
    second_curriculum_id: StrictInt | None = None,
    strategy_id: StrictInt | None = None,
    own_strategy_id: UUID | None = None,
    logged_at: LoggedAt | None = None,
) -> CatalogResult:
    """Log how the person feels in the journal they share with their watch.

    Settle the feeling with them first, as the watch does: a mode, a phase, then a word
    from wavelength_get_curriculum that they choose, medicinal or toxic, and a second
    one if they like. strategy_id is what they did about it, if anything, from
    wavelength_get_strategies, or own_strategy_id from wavelength_list_own_strategies.
    If they only name a strategy, log it on its own and make up no feeling. Leave
    logged_at out for now. Otherwise give the time on their own clock, with its
    offset from UTC if you know it. Then tell them what the answer says was saved.
    """
    return _result(
        logbook.log(
            {
                "curriculum_id": curriculum_id,
                "second_curriculum_id": second_curriculum_id,
                "strategy_id": strategy_id,
                "own_strategy_id": own_strategy_id,
                "logged_at": logged_at,
            }
        )
    )


@server.tool(title="Correct a check-in", annotations=change)
def wavelength_correct_check_in(entry_id: UUID, changes: Changes) -> CatalogResult:
    """Change a check-in that was logged with the goblin. The rest of it stays.

    Settle a new feeling with the person first, as when logging one. Give logged_at
    on their own clock, with its offset from UTC if you know it.
    entry_id comes from wavelength_list_check_ins or from logging it. A check-in
    logged with the watch can only be changed on the watch.
    """
    return _result(
        logbook.correct(
            str(entry_id),
            changes.model_dump(exclude_none=True, exclude={"remove"}),
            frozenset(changes.remove),
        )
    )


@server.tool(title="Delete a check-in", annotations=change)
def wavelength_delete_check_in(entry_id: UUID) -> CatalogResult:
    """Delete a check-in that was logged with the goblin. This can't be undone.

    It also goes from the person's watch. A check-in logged with the watch can only be
    deleted on the watch.
    """
    return _result(logbook.delete(str(entry_id)))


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


@server.tool(
    title="Show your history on the dashboard", annotations=read, meta=HISTORY_META
)
def wavelength_show_history(days: HistoryDays = 365) -> CatalogResult:
    """Return the numbers for the dashboard page's history. Only the page calls this.

    The last days days of the person's own check-ins, counted: never a check-in
    itself, and never the name of a strategy that they added. An error means that
    their journal couldn't be read, never that it is empty.
    """
    history = read_history(days)
    if history.get("ok") is False:
        return _result(history)
    return CallToolResult(
        content=[TextContent(type="text", text="The history is on the dashboard.")],
        structuredContent=history,
    )


def main() -> None:
    """Serve the catalog to an MCP client over standard input and output."""
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
