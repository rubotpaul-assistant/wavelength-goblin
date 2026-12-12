# Wavelength Goblin

Wavelength Goblin is an agent-first interface to the Archetypal Wavelength. Its
primary product surface is a local MCP server: agents can browse the wavelength
catalog, record and revise private check-ins, manage an explicit current state,
review observed transitions, and export or delete the owner's data.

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

The product contract comprises 15 tools:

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
The catalog response includes the revision and SHA-256 hashes of the four source
CSVs. Filters use the stable source IDs. Strategy searches use the strategy's
color layer. Private check-ins, state and lifecycle tools are planned.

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
