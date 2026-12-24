"""The Wavelength dashboard: one phase, drawn as a card in the chat.

goblin-dashboard.html is an exact copy of the page built in workshop-dashboard/
in Geoffe-Ga/geoffe-gallinger. Change it there, then copy it here.
"""

from importlib.resources import files

from wavelength_goblin.catalog import CATALOG

PAGE_URI = "ui://wavelength-goblin/dashboard.html"
PAGE_TYPE = "text/html;profile=mcp-app"
PAGE_META = {"ui": {"prefersBorder": False}}
TOOL_META = {"ui": {"resourceUri": PAGE_URI}}
# For the page alone: a chat that knows this field doesn't offer the tool to the
# model, so a year of numbers stays out of the conversation.
HISTORY_META = {"ui": {"resourceUri": PAGE_URI, "visibility": ["app"]}}
LINK = "https://geoffe-gallinger.com/workshop/wavelength-goblin/dashboard/"
DESCRIPTION = (
    "Show the Wavelength dashboard: one phase, with three words written for it. "
    "Call this when the person asks to see, open, check on or link it, or asks what "
    "a phase looks like. You may also offer it once in a conversation, in one short "
    "sentence, after you explain a phase. Wait for a yes, and drop it after a no. If "
    "the chat can't draw the card, give the one-line summary and the link from the "
    "result. When the card shows, don't repeat it in words. Leave phase_id out to "
    "start at the first phase."
)
# The layers whose words the card shows, and the picture for each.
_WORDS = ((1, "anchor"), (2, "spark"), (3, "flag"))


def page_html() -> str:
    """Read the bundled page."""
    return (
        files("wavelength_goblin").joinpath("goblin-dashboard.html").read_text("utf-8")
    )


def _word(phase_id: int, layer_id: int) -> str:
    """Return the first helpful word written for a layer in a phase."""
    return next(
        str(row["expression"])
        for row in CATALOG["curriculum"]
        if (row["phase_id"], row["layer_id"], row["dosage"])
        == (phase_id, layer_id, "Medicinal")
    )


def dashboard(phase_id: int) -> dict[str, object] | None:
    """Return what the page draws for one phase, or None for an unknown ID."""
    phases = CATALOG["phases"]
    ids = [row["id"] for row in phases]
    if phase_id not in ids:
        return None
    index = ids.index(phase_id)
    colors = {row["id"]: str(row["color"]) for row in CATALOG["layers"]}
    following = phases[(index + 1) % len(phases)]["name"]
    return {
        "version": 1,
        "goblin": "wavelength",
        "empty": False,
        "main": {
            "value": str(phases[index]["name"]),
            "label": f"phase {index + 1} of {len(phases)}",
        },
        "line": "Three words for this phase",
        "bubbles": [
            {
                "glyph": glyph,
                "value": colors[layer_id],
                "label": _word(phase_id, layer_id),
            }
            for layer_id, glyph in _WORDS
        ],
        "action": {
            "label": "Next phase",
            "say": f"Show me the {following} phase on the Wavelength dashboard.",
        },
        "link": LINK,
    }


def summary(phase_id: int) -> str:
    """Say the same in one line, for a chat that can't draw the card."""
    name = next(row["name"] for row in CATALOG["phases"] if row["id"] == phase_id)
    words = ", ".join(_word(phase_id, layer_id) for layer_id, _ in _WORDS)
    return f"{name}: {words}. Dashboard: {LINK}"
