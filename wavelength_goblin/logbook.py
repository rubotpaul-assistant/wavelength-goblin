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
STRATEGY = "strategy_id"
NEEDS_ONE = "A check-in needs a feeling, or a strategy on its own."
NOT_THEIRS = (
    "That isn't one of their own strategies, or they removed it. Choose one from "
    "wavelength_list_own_strategies."
)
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
    logged = {theirs: said.get(ours) for ours, theirs in FIELDS.items()}
    logged["own_strategy_id"] = said.get("own_strategy_id")
    if not _says_something(logged):
        return _nothing_changed(refusal("curriculum_id", NEEDS_ONE))

    def act() -> dict[str, object]:
        journal = Journal()
        chosen = _chosen_strategy(journal, said)
        if chosen is None:
            return refusal("own_strategy_id", NOT_THEIRS)
        # One entry is asked for, but only the zone is used.
        zone = zone_named(journal.ask("entries", {"limit": "1"})["time_zone"])
        at = said.get("logged_at") or datetime.now(zone or UTC)
        moment = _moment(at, zone, known=said.get("logged_at") is not None)
        if moment is None:
            return refusal("logged_at", NO_ZONE)
        row = {
            "entry_id": str(uuid4()),
            **(logged | chosen),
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
        if row["added_by"] != "goblin":
            return _refused(NOT_ADDED_HERE)
        if "logged_at" in said:
            clock = _clock_of(Logged.read(row, zone), zone)
            moment = _moment(said["logged_at"], clock, known=True)
            if moment is None:
                return refusal("logged_at", NO_ZONE)
            row |= moment
        chosen = _chosen_strategy(journal, said)
        if chosen is None:
            return refusal("own_strategy_id", NOT_THEIRS)
        row |= _changes(said, removed) | chosen
        if not _says_something(row):
            return refusal("changes", NEEDS_ONE)
        return _put(journal, row, zone)

    problem = _unclear(said, removed) or _unknown(said)
    return _nothing_changed(problem or careful(act))


def _unclear(said: Row, removed: frozenset[str]) -> dict[str, object] | None:
    """Refuse a correction that says nothing, or two things at once."""
    if not said and not removed:
        return refusal("changes", "Say what to change.")
    # There is only one strategy to take off, whichever kind it is.
    gone = removed | {"own_strategy_id"} if STRATEGY in removed else removed
    if said.keys() & gone:
        return refusal("changes", "The same thing can't be both given and removed.")
    return None


def _changes(said: Row, removed: frozenset[str]) -> Row:
    """Return the journal's fields that a correction touches."""
    changes: Row = dict.fromkeys(map(FIELDS.__getitem__, removed))
    changes |= {theirs: said[ours] for ours, theirs in FIELDS.items() if ours in said}
    if STRATEGY in changes:
        changes["own_strategy_id"] = None
    return changes


def delete(entry_id: str) -> dict[str, object]:
    """Remove a check-in for good, and return what it said."""

    def act() -> dict[str, object]:
        journal = Journal()
        row, zone = _find(journal, entry_id)
        if row["added_by"] != "goblin":
            return _refused(NOT_ADDED_HERE)
        change = {"kind": "delete", "change_id": str(uuid4()), "entry_id": entry_id}
        answer = _stored(journal, Logged.read(row, zone), change)
        if "data" in answer:
            answer["data"] = {"deleted": answer["data"]}
        return answer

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
    if said.get(STRATEGY) is not None and said.get("own_strategy_id") is not None:
        return refusal("own_strategy_id", "Choose one strategy, theirs or everyone's.")
    return None


def _says_something(row: Row) -> bool:
    """Say whether there is a feeling, or a strategy on its own.

    A second feeling needs a first, which is the one that the history counts.
    """
    if row["curriculum_id"] is not None:
        return True
    has_strategy = row["strategy_id"] is not None or row["own_strategy_id"] is not None
    return has_strategy and row["secondary_curriculum_id"] is None


def _chosen_strategy(journal: Journal, said: Row) -> Row | None:
    """Return the fields for one of their own, if one was said, or None if it isn't.

    The journal knows one that the app used to offer by its number in the catalog.
    """
    if said.get("own_strategy_id") is None:
        return {}
    wanted = str(said["own_strategy_id"])
    for one in journal.own_strategies():
        if one["own_strategy_id"] == wanted and not one["archived"]:
            number = one["strategy_id"]
            own = wanted if number is None else None
            return {"strategy_id": number, "own_strategy_id": own}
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
    return _stored(journal, Logged.read(row, zone), change)


def _stored(journal: Journal, logged: Logged, change: Row) -> dict[str, object]:
    """Store a change, and return the check-in that it was about."""
    # What can't be put into words isn't changed.
    told = logged.in_words({})
    reason = journal.store(change)
    if reason is not None:
        return _refused(reason)
    # The change comes first: looking up a name takes time that it may need.
    names = journal.names_for([logged.row])
    return {"ok": True, "data": logged.in_words(names) if names else told}
