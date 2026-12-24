# Wavelength Goblin

Explore the Archetypal Wavelength from an agent conversation. Ask for the
catalog's layers and phases, pick a combination, and look up the words and
self-care invitations its authors attached to it. You choose what resonates.

## Browse the catalog

From the repository root, install the connector in a virtual environment:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install .
```

Configure your Model Context Protocol (MCP) client to launch the installed
`wavelength-goblin-mcp` executable over stdio. Use the executable's absolute
path if your client runs outside the activated environment.

Try asking: “Show me the layers and phases. Once I choose one of each, show me
the curriculum and a strategy for that combination.” The connector looks up
authored entries by catalog ID. For example, ask for self-care invitations
for Beige in the Bottoming Out phase. If a search returns several pages, your
client can continue with the same filters and the returned `next_offset`. You can inspect the
[tool definitions](wavelength_goblin/mcp.py) for the exact filters.

## Read your check-ins

Someone who keeps a signed-in WavelengthWatch journal can ask about it: “How was
last week?” `wavelength_list_check_ins` reads their own entries, by day, mode or
phase. The goblin keeps no journal of its own and stores nothing between requests.
It works only where the hosted goblin is connected to the journal. Anywhere else
the tool says so, and never answers with an empty list.

With permission to write, `wavelength_log_check_in`, `wavelength_correct_check_in`
and `wavelength_delete_check_in` work on the same journal the watch uses. The last
two only touch check-ins that were logged through the goblin. A check-in is a feeling,
a second one if you like, and what you did about it, or a strategy on its own. The
strategies you added on the watch are offered too: `wavelength_list_own_strategies`
reads them, and the watch is where they are changed.

`wavelength_show_history` counts the last 7 to 730 days for the dashboard page. Its
answer is described in `tests/contract/history-schema.json`, and
`tests/contract/history-sample.json` holds one with made-up numbers.

## Where the material comes from

The connector reads a bundled catalog drawn from WavelengthWatch. Browsing
works offline after installation and requires no journal or personal check-in.
The catalog response includes the source revision and file hashes so a reader
can trace the material back to its source. See the
[bundled catalog](wavelength_goblin/catalog.json) for the records and provenance.
`scripts/python/build-catalog.py` rebuilds it from a WavelengthWatch commit.

The MIT identifier in the package metadata applies to the connector code.
For the catalog’s separate attribution and redistribution terms, consult the
[catalog licensing discussion](https://github.com/rubotpaul-assistant/wavelength-goblin/issues/6).
