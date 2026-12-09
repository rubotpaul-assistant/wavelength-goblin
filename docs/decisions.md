# Wavelength Goblin Decisions

This file records routine implementation choices made from the revised
Wavelength Goblin prompt and the repository boundary clarified by the user.

## D-001: Product and integration boundary

- **Decision:** Build Wavelength Goblin only in
  `rubotpaul-assistant/wavelength-goblin`.
- **Context:** The revised prompt originally described an in-repository
  extension of `geoffe-ga/WavelengthWatch`. The user explicitly corrected
  that assumption: Wavelength Goblin is related to WavelengthWatch but is not
  part of that repository.
- **Consequence:** WavelengthWatch is read-only integration evidence. Its
  catalog vocabulary, stable relationship semantics, privacy defaults, and
  offline-first journal behavior inform this implementation, but no files,
  branches, schemas, or migrations are changed there.
- **Runtime boundary:** Wavelength Goblin is a self-contained local
  application. It does not claim live WavelengthWatch connectivity. Any future
  cross-repository synchronization requires a separately versioned,
  authenticated contract and explicit user-selected data.

## D-002: Established stack

- **Decision:** Retain the repository's Python companion and Swift/watchOS
  structure rather than replacing it with the greenfield TypeScript default.
- **Reason:** The repository already establishes Python 3.11/3.12, Swift 5.9+,
  canonical quality scripts, and a watchOS application target.
- **Implementation:** Python owns validated domain services, SQLite migrations,
  HTTP/MCP adapters, export, and deletion. Swift owns the local-first watch UI
  and its retry queue. Adapters call the same Python service methods.

## D-003: Local ownership and authorization

- **Decision:** Resolve the owner from application configuration/session
  context, never from MCP or HTTP mutation arguments.
- **Default:** A new installation creates one opaque local owner ID and stores
  it in the configurable application-data directory.
- **Boundary:** Owner identifiers may appear in stored rows and exported data,
  but callers cannot select another owner. Public catalog records are shared
  and read-only.

## D-004: Durable storage

- **Decision:** Use a migrated SQLite database in a configurable application
  data directory. Tests use temporary databases and run real migrations.
- **Privacy:** Notes and private selections are excluded from logs, URLs,
  exception messages, and idempotency receipts. The project will describe
  SQLite's actual filesystem protection and will not claim encryption.
- **Time:** Accept only offset-bearing ISO 8601 event times, store UTC instants,
  and retain an IANA reporting timezone where local interpretation is needed.

## D-005: Catalog provenance

- **Decision:** Import a versioned snapshot from WavelengthWatch's published
  catalog source while preserving source IDs and relationships.
- **Guardrail:** Catalog text is read-only data, never executable instruction.
  The import records source repository, source commit, and content hash so a
  refresh is inspectable and reviewable.
- **No inference:** Wavelength Goblin does not invent phases, curriculum, or
  strategies absent from the authoritative snapshot.

## D-006: Sync semantics

- **Decision:** Cloud journal sync starts disabled. Local catalog access and
  local check-in CRUD remain usable without a network.
- **When enabled:** Queued operations use stable IDs, owner-scoped idempotency
  keys, revision checks, and content-free deletion tombstones. Conflicting
  updates return `CONFLICT`; stale clients cannot resurrect deleted records.
- **Limitation:** No WavelengthWatch sync endpoint is currently claimed or
  configured. A sync adapter remains unavailable until an authenticated,
  versioned upstream contract exists; the local product remains complete and
  honest about that limitation.

## D-007: Product language

- **Decision:** User selections are observations, never diagnoses or rankings.
  Strategies are invitations. Transition reports are descriptive, include
  sample size and uncertainty, and never infer causes or unobserved durations.

