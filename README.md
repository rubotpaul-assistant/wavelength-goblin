# Wavelength Goblin

Wavelength Goblin is an agent-first interface to the Archetypal Wavelength. Its
MCP server lets an assistant browse layers, phases, curriculum expressions and
self-care strategies. The same five catalog tools run locally or through the
Workshop pilot. This release has no journal or personal state to export.

This repository is **not WavelengthWatch**. WavelengthWatch is a separate,
read-only reference for the catalog vocabulary and existing journal semantics.
No WavelengthWatch client, backend, schema, or migration is part of the Goblin
runtime, and the Goblin does not claim live connectivity to WavelengthWatch.

## Product principles

- **MCP first** — the supported product interface is designed for agents, not
  as a port of the watch UI.
- **Local and private by default** — private state belongs to one opaque local
  owner; callers cannot select another owner.
- **Explicit, not inferred** — current state is chosen or cleared directly. It
  is never inferred from notes or silently changed by historical edits.
- **Descriptive, not diagnostic** — check-ins are observations, strategies are
  invitations, and transition reviews do not rank phases, infer causes, or
  invent unobserved duration.
- **Honest integration boundaries** — cloud sync remains unavailable until a
  separately versioned and authenticated contract exists.

## Intended MCP surface

The design describes 15 tools. The five catalog tools are implemented. The ten
private check-in and lifecycle tools below are planned.

### Catalog discovery

- `wavelength_get_catalog`
- `wavelength_list_layers`
- `wavelength_list_phases`
- `wavelength_get_curriculum`
- `wavelength_get_strategies`

### Private check-ins

- `wavelength_create_check_in`
- `wavelength_get_check_in`
- `wavelength_list_check_ins`
- `wavelength_update_check_in`
- `wavelength_delete_check_in`

### State, review, and privacy lifecycle

- `wavelength_set_current_state`
- `wavelength_get_current_state`
- `wavelength_review_transitions`
- `wavelength_export_data`
- `wavelength_delete_all_data`

All adapters must use the same validated domain services and owner boundary.
Tool success and domain failure use stable envelopes:

```json
{"ok": true, "data": {}}
```

```json
{
  "ok": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Choose a valid layer and phase combination.",
    "field": "phase_id"
  }
}
```

## Repository status

The Workshop connector serves the five read-only catalog tools above. It bundles
11 layers, six phases, curriculum expressions and self-care strategies from
[WavelengthWatch revision ebc4b1c](https://github.com/Geoffe-Ga/WavelengthWatch/tree/ebc4b1ce7829731661781fb60b6deaf024e3a2bd/backend/tools/data).
The catalog response includes the revision and SHA-256 hashes of all four source
CSVs. The upstream revision does not specify redistribution terms for the
catalog. The MIT identifier in this project's metadata describes its code.
Catalog attribution and terms are tracked in
[issue #6](https://github.com/rubotpaul-assistant/wavelength-goblin/issues/6).

### Try a catalog lookup

1. Ask your assistant to list the layers and phases. Beige has ID 1 and
   Bottoming Out has ID 5.
2. Ask for self-care strategies for that pair. The tool call is
   `wavelength_get_strategies(layer_id=1, phase_id=5)`. Its three entries
   include “Readjusting posture.”
3. For a curriculum expression, ask for
   `wavelength_get_curriculum(layer_id=1, phase_id=1)` (Beige, Rising).
   Each record retains the source's dosage label.

There are 108 curriculum entries across 54 color/phase pairs and 156 strategies
across 49 pairs. In strategy results, `layer_id: 0` identifies the Self-care
category and `color_layer_id` identifies its color. The existing tool argument
`layer_id` filters that color. Omit it for all colors. Self-care (0) and Clear
Light (10) are valid catalog layers with no color-specific rows in this
snapshot. Valid filters can return an empty list. Invalid IDs and unrecognized
fields produce tool errors.

All five reads accept optional `offset` (starting at 0) and `limit` (1–100).
A paged result includes `next_offset`; use it with the same filters until it
is null. Filtering happens before pagination. For `wavelength_get_catalog`,
each page contains the same ID-ordered slice of each collection and includes
the source revision. Omit both arguments for the original full response.

The `Sources/` SwiftUI target displays a greeting. The catalog and its tools
run in the Python package. The separate WavelengthWatch app is not required.

Install the local connector with `python -m pip install .` and configure your
MCP client's stdio command as `wavelength-goblin-mcp`. Railway uses the same
package behind the Creekmasons Workshop gateway. The service is stateless.

The authoritative implementation lives only in
`rubotpaul-assistant/wavelength-goblin`. The upstream WavelengthWatch remote and
any imported `frontend/` sources are reference material, not the product entry
point.

## Development

The current Python baseline supports Python 3.11 and 3.12. Create an isolated
environment and install the development dependencies:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

Run the repository's Python gate:

```bash
./scripts/python/check-all.sh
```

Changes are complete only when the relevant local gates pass on the exact Git
head, the installable package is exercised through a real MCP SDK client, and
the worktree diff has been reviewed. Imported watchOS checks apply only when
`frontend/` is intentionally changed.

## Safety and data lifecycle

- Private notes and selections must not appear in logs, URLs, exception text,
  or idempotency receipts.
- Event times require an explicit offset and are stored as UTC instants.
- Export never includes credentials.
- Full deletion requires distinct confirmation and removes private local state;
  shared read-only catalog data and content-free deletion metadata may remain.
- SQLite filesystem storage is not described as encrypted unless encryption is
  actually configured and verified.
