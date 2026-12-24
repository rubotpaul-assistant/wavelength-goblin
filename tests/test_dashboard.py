"""The dashboard tool, its data and the page that draws it."""

import hashlib
import sys

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client
from mcp.types import TextContent, TextResourceContents
from pydantic import AnyUrl

from wavelength_goblin.catalog import CATALOG
from wavelength_goblin.dashboard import (
    LINK,
    PAGE_TYPE,
    PAGE_URI,
    dashboard,
    page_html,
    summary,
)
from wavelength_goblin.mcp import wavelength_show_history

# The page is built in Geoffe-Ga/geoffe-gallinger (workshop-dashboard/). Copy a new
# build here and update this hash together; don't edit the copy.
PAGE_SHA256 = "3690f526e55f58163a6cde58960ae4057913e32f6e50fd439b4412417261fd15"


def test_the_page_is_an_unedited_copy() -> None:
    """Every goblin ships the same page."""
    assert hashlib.sha256(page_html().encode()).hexdigest() == PAGE_SHA256


def test_the_first_phase() -> None:
    """Show a phase by name, three words for it, and the next one to try."""
    assert dashboard(1) == {
        "version": 1,
        "goblin": "wavelength",
        "empty": False,
        "main": {"value": "Rising", "label": "phase 1 of 6"},
        "line": "Three words for this phase",
        "bubbles": [
            {"glyph": "anchor", "value": "Beige", "label": "Commitment"},
            {"glyph": "spark", "value": "Purple", "label": "Inspiration"},
            {"glyph": "flag", "value": "Red", "label": "Leading"},
        ],
        "action": {
            "label": "Next phase",
            "say": "Show me the Peaking phase on the Wavelength dashboard.",
        },
        "link": LINK,
    }


def test_every_phase_has_a_dashboard_and_the_last_leads_to_the_first() -> None:
    """The button walks around the whole cycle."""
    names = [row["name"] for row in CATALOG["phases"]]
    for row, following in zip(CATALOG["phases"], [*names[1:], names[0]], strict=True):
        assert isinstance(row["id"], int)
        data = dashboard(row["id"])
        assert data is not None
        assert str(following) in str(data["action"])
    assert dashboard(0) is None


def test_the_words_are_always_the_helpful_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    """The catalog also lists what each layer looks like overdone."""
    rows = CATALOG["curriculum"]
    helpful = {row["expression"] for row in rows if row["dosage"] == "Medicinal"}
    monkeypatch.setitem(CATALOG, "curriculum", rows[::-1])
    for phase in CATALOG["phases"]:
        assert isinstance(phase["id"], int)
        words = summary(phase["id"]).partition(": ")[2].partition(". ")[0]
        assert set(words.split(", ")) <= helpful


@pytest.mark.asyncio
async def test_a_chat_can_show_the_card() -> None:
    """Follow the tool to its page the way an MCP Apps host does."""
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "wavelength_goblin.mcp"]
    )
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        tool = tools["wavelength_show_dashboard"]
        assert tool.meta == {"ui": {"resourceUri": PAGE_URI}}
        assert tool.annotations is not None
        assert tool.annotations.readOnlyHint
        assert "required" not in tool.inputSchema

        resources = (await client.list_resources()).resources
        assert [str(resource.uri) for resource in resources] == [PAGE_URI]
        page = (await client.read_resource(AnyUrl(PAGE_URI))).contents[0]
        assert isinstance(page, TextResourceContents)
        assert page.mimeType == PAGE_TYPE
        assert page.text == page_html()

        result = await client.call_tool(tool.name, {"phase_id": 2})
        assert result.structuredContent == dashboard(2)
        assert isinstance(result.content[0], TextContent)
        assert result.content[0].text.startswith("Peaking: ")
        assert LINK in result.content[0].text
        assert (await client.call_tool(tool.name, {"phase_id": 99})).isError


@pytest.mark.asyncio
async def test_the_history_is_for_the_page_alone() -> None:
    """Keep a year of numbers out of the chat, and an error in sight."""
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "wavelength_goblin.mcp"]
    )
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        tool = tools["wavelength_show_history"]
        assert tool.meta == {"ui": {"resourceUri": PAGE_URI, "visibility": ["app"]}}
        for days in (6, 731, "30", True):
            assert (await client.call_tool(tool.name, {"days": days})).isError

        # No journal is connected here, and that must not look like an empty one.
        result = await client.call_tool(tool.name, {})
        assert result.isError
        assert result.structuredContent is not None
        assert result.structuredContent["error"]["code"] == "NOT_CONNECTED"


def test_the_numbers_stay_out_of_the_words(monkeypatch: pytest.MonkeyPatch) -> None:
    """A chat that shows the tool to the model anyway gets one short line."""
    history = {"version": 1, "goblin": "wavelength", "empty": True}
    monkeypatch.setattr("wavelength_goblin.mcp.read_history", lambda _days: history)
    result = wavelength_show_history(30)
    assert result.structuredContent == history
    assert not result.isError
    assert [part.text for part in result.content if isinstance(part, TextContent)] == [
        "The history is on the dashboard."
    ]
