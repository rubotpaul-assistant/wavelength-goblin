"""Logging, correcting and deleting someone's own check-ins.

The journal lets the goblin change only what was logged through it. A check-in
from the watch is changed on the watch.
"""

from datetime import UTC, datetime, tzinfo
from uuid import uuid4

from wavelength_goblin.catalog import CATALOG
from wavelength_goblin.journal import (
    FEELINGS,
    UNREADABLE,
    UNSURE,
    Journal,
    JournalError,
    Logged,
    Row,
    careful,
    refusal,
    zone_named,
)

OFFERED = {row["id"] for row in CATALOG["strategies"]}
# The words a chat uses, and the journal's own.
FIELDS = {
    "curriculum_id": "curriculum_id",
    "second_curriculum_id": "secondary_curriculum_id",
    "strategy_id": "strategy_id",
}
# What the journal answers when it won't store a change.
NOT_ADDED_HERE = "not_added_here"
REASONS = {
    NOT_ADDED_HERE: "This was logged with the watch. Change or delete it there.",
    "bad_date": "The time has to be after 2019, and at most a day from now.",
    "bad_offset": "No place on Earth is that far from UTC.",
    "unknown_feeling": "The journal doesn't have this feeling.",
    "unknown_strategy": "The journal doesn't have this strategy.",
    "unknown_entry": "There is no such check-in. It may have been deleted.",
    "journal_full": "The journal is full. Deleting a check-in still works.",
}
NO_ZONE = (
    "It isn't known where the person is. Ask, and give logged_at with its offset "
    "from UTC, like 2026-01-05T21:14-08:00."
)


def log(said: Row) -> dict[str, object]:
    """Add a check-in, now unless a time was said, and return it in words."""

    def act() -> dict[str, object]:
        journal = Journal()
        # One entry is asked for, but only the zone is used.
        zone = zone_named(journal.ask("entries", {"limit": "1"})["time_zone"])
        at = said.get("logged_at") or datetime.now(zone or UTC)
        moment = _moment(at, zone, known=said.get("logged_at") is not None)
        if moment is None:
            return refusal("logged_at", NO_ZONE)
        row = {
            "entry_id": str(uuid4()),
            **{theirs: said.get(ours) for ours, theirs in FIELDS.items()},
            "own_strategy_id": None,
            "initiated_by": "self",
            "added_by": "goblin",
        }
        return _put(journal, row | moment, zone)

    return _nothing_changed(_unknown(said) or careful(act))


def correct(
    entry_id: str, said: Row, removed: frozenset[str] = frozenset()
) -> dict[str, object]:
    """Change what was said and keep the rest of the check-in as it was."""

    def act() -> dict[str, object]:
        journal = Journal()
        row, zone = _find(journal, entry_id)
        if "logged_at" in said:
            clock = _clock_of(Logged.read(row, zone), zone)
            moment = _moment(said["logged_at"], clock, known=True)
            if moment is None:
                return refusal("logged_at", NO_ZONE)
            row |= moment
        row |= dict.fromkeys(map(FIELDS.__getitem__, removed))
        row |= {theirs: said[ours] for ours, theirs in FIELDS.items() if ours in said}
        if "strategy_id" in said or "strategy_id" in removed:
            row["own_strategy_id"] = None
        return _put(journal, row, zone)

    if not said and not removed:
        return _nothing_changed(refusal("changes", "Say what to change."))
    if said.keys() & removed:
        return _nothing_changed(
            refusal("changes", "The same thing can't be both given and removed.")
        )
    return _nothing_changed(_unknown(said) or careful(act))


def delete(entry_id: str) -> dict[str, object]:
    """Remove a check-in for good, and return what it said."""

    def act() -> dict[str, object]:
        journal = Journal()
        row, zone = _find(journal, entry_id)
        change = {"kind": "delete", "change_id": str(uuid4()), "entry_id": entry_id}
        gone = {"deleted": Logged.read(row, zone).in_words()}
        return _stored(journal, row, change, gone)

    return _nothing_changed(careful(act))


def _nothing_changed(answer: dict[str, object]) -> dict[str, object]:
    """Add to a failure that nothing was saved, unless that isn't known."""
    error = answer.get("error")
    if not isinstance(error, dict) or error["code"] == UNSURE:
        return answer
    message = f"{error['message']} Nothing was changed."
    return {**answer, "error": {**error, "message": message}}


def _clock_of(logged: Logged, zone: tzinfo | None) -> tzinfo | None:
    """Return the clock someone was on, so that another time can be read on it."""
    if not logged.clock_known:
        return None
    if zone is not None and logged.at.astimezone(zone).utcoffset() == (
        logged.at.utcoffset()
    ):
        # At home, where the clocks may have changed between the two times.
        return zone
    return logged.at.tzinfo


def _unknown(said: Row) -> dict[str, object] | None:
    """Refuse an ID that isn't offered. Nothing here guesses what was meant."""
    for name in FIELDS:
        chosen = said.get(name)
        options = OFFERED if name == "strategy_id" else FEELINGS.keys()
        if chosen is not None and chosen not in options:
            return refusal(name, "Choose an ID from the catalog.")
    if "curriculum_id" in said and said["curriculum_id"] is None:
        return refusal("curriculum_id", "A check-in needs a feeling.")
    return None


def _moment(at: datetime, clock: tzinfo | None, *, known: bool) -> Row | None:
    """Return a time as the journal keeps it, or None when it could be any place's.

    A time without an offset is one on the person's own clock.
    """
    if at.tzinfo is None:
        if clock is None:
            return None
        at = at.replace(tzinfo=clock)
    offset = at.utcoffset()
    # Now is now everywhere. Without a clock to go by, leave the offset empty.
    if offset is None or (clock is None and not known):
        minutes = None
    else:
        minutes = int(offset.total_seconds() // 60)
    return {"created_at": at.isoformat(), "utc_offset_minutes": minutes}


def _find(journal: Journal, entry_id: str) -> tuple[Row, tzinfo | None]:
    """Read the check-in to change, and the zone the watch last sent."""
    found = journal.ask(f"entries/{entry_id}")
    row: Row = found["entry"]
    return row, zone_named(found["time_zone"])


def _refused(reason: str) -> dict[str, object]:
    """Say why the journal wouldn't store something. Nothing was changed."""
    if reason not in REASONS:
        return JournalError(UNREADABLE).answer()
    error = {"code": reason.upper(), "message": REASONS[reason]}
    return {"ok": False, "error": error}


def _put(journal: Journal, row: Row, zone: tzinfo | None) -> dict[str, object]:
    kept = {name: value for name, value in row.items() if name != "added_by"}
    change = {"kind": "put", "change_id": str(uuid4()), **kept}
    return _stored(journal, row, change, Logged.read(row, zone).in_words())


def _stored(journal: Journal, row: Row, change: Row, told: Row) -> dict[str, object]:
    """Store a change, and return what to tell the person."""
    if row["added_by"] != "goblin":
        return _refused(NOT_ADDED_HERE)
    reason = journal.store(change)
    return {"ok": True, "data": told} if reason is None else _refused(reason)
