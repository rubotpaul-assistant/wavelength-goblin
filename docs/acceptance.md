# Wavelength Goblin Acceptance Plan

## Authority and scope

- **Implementation repository:** `rubotpaul-assistant/wavelength-goblin`
- **Authoritative product prompt:**
  `goblin-prompts-revised/06-wavelength.md` from
  `goblin-prompts-revised---07649930-2256-4c21-ab7d-6f269d550858.zip`
- **Read-only reference:** `geoffe-ga/WavelengthWatch`
- **Explicit exclusion:** No WavelengthWatch branch, schema, migration, client,
  or backend change belongs to this build.

The MVP is complete only when every slice below is implemented, tested, and
traceable to a merged PR. A green scaffold is not product completion.

## Existing-action inventory and MCP mapping

The WavelengthWatch reference currently provides these user-visible actions.
Wavelength Goblin preserves their vocabulary and semantics while exposing a
separate local product contract.

| Reference action | Reference evidence | Wavelength Goblin MCP surface |
| --- | --- | --- |
| Browse the aggregated layer/phase catalog | `GET /api/v1/catalog` | `wavelength_get_catalog` |
| Browse layers | `GET /api/v1/layer` | `wavelength_list_layers` |
| Browse phases | `GET /api/v1/phase` | `wavelength_list_phases` |
| Browse medicinal/toxic curriculum | `GET /api/v1/curriculum` | `wavelength_get_curriculum` |
| Browse strategies by layer/phase | `GET /api/v1/strategy` | `wavelength_get_strategies` |
| Create a local-first journal observation | `JournalClient.submit` and `POST /api/v1/journal` | `wavelength_create_check_in` |
| Read journal history | local repository and `GET /api/v1/journal` | `wavelength_get_check_in`, `wavelength_list_check_ins` |
| Correct a journal observation | `PUT /api/v1/journal/{id}` | `wavelength_update_check_in` |
| Delete a journal observation | `DELETE /api/v1/journal/{id}` | `wavelength_delete_check_in` |
| Opt into or pause cloud sync | `SyncSettings.cloudSyncEnabled` | settings in export/deletion contract; adapter configuration, never a tool-side owner choice |
| Retry failed local submissions | `JournalQueueItem` and idempotency header | internal queue using the same create/update/delete service methods |
| Explicitly select or clear current state | required new Goblin behavior | `wavelength_set_current_state`, `wavelength_get_current_state` |
| Review observed transitions | required new Goblin behavior | `wavelength_review_transitions` |
| Export all local data | required shared contract | `wavelength_export_data` |
| Delete all local user data | required shared contract | `wavelength_delete_all_data` |

## Eight dependency-ordered acceptance slices

### Slice 1 — Storage, owner boundary, and migrations

**Outcome:** A migrated local SQLite store provides one opaque owner context,
UTC timestamps, revisions, owner-scoped idempotency receipts, settings, and
content-free tombstones.

**Acceptance evidence:**

- Fresh install and upgrade migrations run transactionally and idempotently.
- Caller input cannot select an owner; cross-owner reads/writes return
  `UNAUTHORIZED` or `NOT_FOUND` without leaking existence.
- Offset-free timestamps, booleans used as integers, unknown fields, invalid
  enums, and invalid patches fail atomically.
- Restart tests prove durable persistence.

### Slice 2 — Authoritative catalog projection

**Outcome:** The versioned WavelengthWatch catalog snapshot is imported with
stable public IDs and relationship validation.

**Acceptance evidence:**

- Catalog, layer, phase, curriculum, and strategy queries return deterministic
  pagination and documented sort order.
- Medicinal and toxic expressions remain descriptive data; no phase is ranked.
- Invalid layer/phase/curriculum/strategy combinations return
  `VALIDATION_ERROR` without mutation.
- Provenance records the source commit and content hash.

### Slice 3 — Check-in lifecycle

**Outcome:** Create, get, list, correct, backdate, and delete check-ins through
one service used by all adapters.

**Acceptance evidence:**

- Required layer/phase relationships and optional secondary curriculum,
  strategy, and note are validated.
- Creation time is immutable; `occurred_at` may be corrected/backdated.
- List filters use inclusive start, exclusive end, deterministic ordering, and
  cursor pagination (`limit` default 50, maximum 100).
- Idempotent retries do not duplicate writes; conflicting key reuse returns
  `CONFLICT`; deletion replay returns a content-free receipt.
- Clearing/deleting private text removes it from application-managed content
  stores and does not retain it in logs or receipts.

### Slice 4 — Explicit current state and strategy invitations

**Outcome:** Current state is a separate explicit selection, never inferred
from notes or silently replaced by historical edits.

**Acceptance evidence:**

- Set and clear are mutually exclusive and atomic.
- Creating, backdating, editing, or deleting unrelated check-ins does not
  change current state.
- Deleting a source check-in clears only its reference and retains the selected
  layer/phase.
- Strategy lookup can use explicit IDs or current state; missing current state
  returns an actionable `NO_MATCH` error.

### Slice 5 — Offline queue and conflict safety

**Outcome:** Local catalog and journal operations remain usable offline; sync
is opt-in, pausable, idempotent, and conflict-safe.

**Acceptance evidence:**

- With sync disabled, no journal upload occurs.
- Enabling sync and replaying a queue twice creates no duplicates.
- Revision conflicts preserve the unsent local version for user resolution.
- Two-client conflicting edit and delete-versus-stale-update tests prove no
  silent data loss or resurrection.
- Tombstones retain only owner-scoped synchronization metadata, never notes.

### Slice 6 — Transparent transition review

**Outcome:** Range-and-timezone reports describe observations without diagnosis
or fabricated duration.

**Acceptance evidence:**

- Reports include observation count, distinct observed dates, gaps, adjacent
  transitions, and repeated two-/three-observation sequences with count >= 2.
- Ordering uses effective time then stable ID.
- Zero/one observation, tied timestamp, sparse gap, repeated sequence, and
  timezone-boundary fixtures pass.
- Fewer than two observations returns no transitions plus an
  insufficient-data explanation.
- No causal claim, linear achievement score, diagnosis, or inferred duration
  appears in output.

### Slice 7 — Export, deletion, and privacy lifecycle

**Outcome:** JSON/CSV export and owner-scoped full deletion cover all local
private state without exposing secrets.

**Acceptance evidence:**

- JSON includes schema version, records, settings, relationships, queue state,
  and provenance; CSV creates one file per entity with stable foreign keys.
- Exports return local artifact references and never include credentials.
- `DELETE_ALL_USER_DATA` is required after distinct confirmation.
- Full deletion removes journals, current state, settings, queues, private sync
  content, and content-bearing caches while retaining shared read-only catalog
  plus necessary content-free deletion metadata.
- Documentation states backup/export deletion limits honestly.

### Slice 8 — Real MCP transport, watch UI, and final verification

**Outcome:** Every named tool is discoverable and callable through an actual
SDK transport; the watch UI exercises the same durable behavior.

**Acceptance evidence:**

- Tool schemas reject unknown fields and declare read/write/destructive
  annotations supported by the SDK.
- Success/failure envelopes and domain error codes match the prompt.
- SDK-client integration tests cover discovery plus successful and failing
  calls for every required tool.
- `docs/mcp.md` documents arguments, defaults, results, errors, annotations,
  and one valid example per tool plus a connection example.
- Watch UI provides catalog browsing, check-in CRUD, explicit state, useful
  empty/error states, labeled controls, keyboard/accessibility support where
  applicable, and local persistence.
- Python and Swift repository-native gates, build/package checks, acceptance
  tests, exact-head CI, review, and final clean-worktree audit pass. Apple-only
  checks remain explicitly unverified until run on compatible tooling.

## Required response envelopes

Domain success:

```json
{"ok": true, "data": {}}
```

Domain failure:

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

Allowed domain codes are `VALIDATION_ERROR`, `NOT_FOUND`, `CONFLICT`,
`NO_MATCH`, `INTEGRATION_UNAVAILABLE`, and `UNAUTHORIZED`. Protocol-level MCP
errors remain reserved for malformed protocol requests.

## Completion ledger

| Slice | Issue | PR | Tests/evidence | Status |
| --- | --- | --- | --- | --- |
| 1 | Not filed | — | — | Not started |
| 2 | Not filed | — | — | Not started |
| 3 | Not filed | — | — | Not started |
| 4 | Not filed | — | — | Not started |
| 5 | Not filed | — | — | Not started |
| 6 | Not filed | — | — | Not started |
| 7 | Not filed | — | — | Not started |
| 8 | Not filed | — | — | Not started |

