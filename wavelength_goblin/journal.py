"""Someone's own check-ins, read from their WavelengthWatch journal.

The gateway hands each tool call the journal's address and a pass that opens one
person's journal for a minute. Nothing is kept here. What the server answers is
described in backend/docs/journal-sync.md in Geoffe-Ga/WavelengthWatch.
"""

import http.client
import json
import os
import time as clock
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo
from http import HTTPStatus
from typing import Any
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from wavelength_goblin.catalog import CATALOG, RETIRED_STRATEGIES, unknown_id

# The gateway stops a call after 20 seconds, and then it can't say why. So nothing
# new is started after 11, and no one step may wait longer than 4.
SECONDS_PER_CALL = 11
SECONDS_PER_STEP = 4
PIECE = 64 * 1024
LARGEST_ANSWER = 4 * 1024 * 1024
SERVER_PAGE = 200
PAGES_PER_CALL = 3
NO_SUCH_ENTRY = "There is no such entry to go on from."
# Nowhere is further than this ahead of UTC, or behind it.
FURTHEST_AHEAD = timedelta(hours=14)
FURTHEST_BEHIND = timedelta(hours=12)
FIRST_DAY, LAST_DAY = date(2000, 1, 1), date(2100, 1, 1)

UNKNOWN = "no longer in the word list"
OWN_STRATEGY = "one you added on the watch"

BOTH_FEELINGS = ("curriculum_id", "secondary_curriculum_id")
IN_UTC = "Where this was logged isn't known, so the time is in UTC."

Row = dict[str, Any]


NOT_CONNECTED = "NOT_CONNECTED"
NOT_ALLOWED = "NOT_ALLOWED"
TOO_MANY_REQUESTS = "TOO_MANY_REQUESTS"
UNREACHABLE = "UNREACHABLE"
UNREADABLE = "UNREADABLE"
PLACE_IS_GONE = "PLACE_IS_GONE"
MESSAGES = {
    NOT_CONNECTED: (
        "The WavelengthWatch journal isn't connected to Wavelength Goblin. The word "
        "list still works."
    ),
    NOT_ALLOWED: (
        "The journal didn't accept Wavelength Goblin's pass. That needs fixing where "
        "the goblin is hosted. Connecting again won't help."
    ),
    TOO_MANY_REQUESTS: "The journal has been asked too often. Try again in {wait}.",
    UNREACHABLE: (
        "The journal can't be reached right now, so this says nothing about what is "
        "in it. Try again in a few minutes."
    ),
    UNREADABLE: (
        "The journal answered with something Wavelength Goblin can't read, so this "
        "says nothing about what is in it."
    ),
    PLACE_IS_GONE: (
        "The check-in to go on from has been deleted. Start again without before."
    ),
}


class JournalError(Exception):
    """The journal couldn't be read. Says why, and nothing about anyone."""

    def __init__(self, code: str, wait: str = "") -> None:
        """Keep what the person is told."""
        super().__init__(MESSAGES[code].format(wait=wait))
        self.code = code

    def answer(self) -> dict[str, object]:
        """Return the error as a tool's answer, which is never an empty list."""
        return {"ok": False, "error": {"code": self.code, "message": str(self)}}


class Journal:
    """The journal that one tool call may open, for as long as the call may take."""

    def __init__(self) -> None:
        """Take what the gateway handed over, or say there is no journal."""
        address = urlsplit(os.getenv("WAVELENGTH_JOURNAL_URL", ""))
        entry_pass = os.getenv("WAVELENGTH_JOURNAL_PASS")
        if address.scheme != "https" or not address.hostname or not entry_pass:
            raise JournalError(NOT_CONNECTED)
        self._host, self._port = address.hostname, address.port
        self._headers = {
            "Authorization": f"Bearer {entry_pass}",
            "Accept": "application/json",
        }
        self._stop_at = clock.monotonic() + SECONDS_PER_CALL

    def out_of_time(self) -> bool:
        """Say whether it is too late to start anything new."""
        return clock.monotonic() >= self._stop_at

    def ask(self, path: str, query: dict[str, str]) -> Row:
        """Read one answer, or raise what went wrong."""
        target = f"/api/v2/journal/{path}?{urlencode(query)}"
        try:
            try:
                return self._ask_once(target)
            except ConnectionError:
                # Dropped halfway. Reading twice does no harm.
                return self._ask_once(target)
        except (OSError, http.client.HTTPException):
            raise JournalError(UNREACHABLE) from None

    def _ask_once(self, target: str) -> Row:
        self._check_the_time()
        client = http.client.HTTPSConnection(
            self._host, self._port, timeout=SECONDS_PER_STEP
        )
        try:
            client.request("GET", target, headers=self._headers)
            response = client.getresponse()
            return understand(response, self._read(response))
        finally:
            client.close()

    def _read(self, response: http.client.HTTPResponse) -> bytes:
        raw = b""
        self._check_the_time()
        while piece := response.read1(PIECE):
            raw += piece
            if len(raw) > LARGEST_ANSWER:
                raise JournalError(UNREADABLE)
            self._check_the_time()
        if response.length:
            raise ConnectionResetError
        return raw

    def _check_the_time(self) -> None:
        if self.out_of_time():
            raise TimeoutError


def understand(response: http.client.HTTPResponse, raw: bytes) -> Row:
    """Return what the journal said, or raise what its refusal means."""
    status = response.status
    if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        raise JournalError(NOT_ALLOWED)
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        wait = response.getheader("Retry-After", "")
        raise JournalError(
            TOO_MANY_REQUESTS, f"{wait} seconds" if wait.isdecimal() else "a minute"
        )
    if status >= HTTPStatus.INTERNAL_SERVER_ERROR:
        raise JournalError(UNREACHABLE)
    try:
        answer = json.loads(raw)
    except (ValueError, RecursionError):
        answer = None
    if status == HTTPStatus.NOT_FOUND:
        raise JournalError(_what_is_not_found(answer))
    if status != HTTPStatus.OK or not isinstance(answer, dict):
        raise JournalError(UNREADABLE)
    return answer


def _what_is_not_found(answer: object) -> str:
    """Tell a deleted check-in from a journal that is switched off or away."""
    detail = answer.get("detail") if isinstance(answer, dict) else None
    if detail == NO_SUCH_ENTRY:
        return PLACE_IS_GONE
    # What the server says when its journal is off. A host with no server behind
    # it answers in words of its own.
    return NOT_CONNECTED if detail == "Not Found" else UNREACHABLE


@dataclass(frozen=True)
class Search:
    """Which check-ins someone asked for. Both days are included."""

    from_date: date | None = None
    to_date: date | None = None
    layer_id: int | None = None
    phase_id: int | None = None
    limit: int = 50
    before: str | None = None

    def problem(self) -> dict[str, object] | None:
        """Refuse a search that nothing could fit, which would look empty."""
        if self.from_date and self.to_date and self.from_date > self.to_date:
            return _refusal("from_date", "from_date must not be after to_date.")
        if self.layer_id is not None and self.layer_id not in MODES:
            return _refusal("layer_id", "No feelings belong to this layer.")
        return None

    def query(self) -> dict[str, str]:
        """Ask for every moment that is one of these days somewhere on Earth."""
        query = {"limit": str(SERVER_PAGE)}
        if self.from_date is not None:
            first = min(max(self.from_date, FIRST_DAY), LAST_DAY)
            query["from"] = (_midnight(first) - FURTHEST_AHEAD).isoformat()
        if self.to_date is not None:
            after = min(max(self.to_date, FIRST_DAY), LAST_DAY) + timedelta(days=1)
            query["to"] = (_midnight(after) + FURTHEST_BEHIND).isoformat()
        return query

    def by_feeling(self) -> bool:
        """Say whether a check-in has to be placed on the wavelength to fit."""
        return self.layer_id is not None or self.phase_id is not None

    def covers(self, day: date) -> bool:
        """Say whether a local day is one that was asked for."""
        return (self.from_date is None or day >= self.from_date) and (
            self.to_date is None or day <= self.to_date
        )

    def wants(self, row: Row) -> bool:
        """Say whether either feeling fits, on both counts at once."""
        if not self.by_feeling():
            return True
        return any(
            self.layer_id in (None, feeling["layer_id"])
            and self.phase_id in (None, feeling["phase_id"])
            for name in BOTH_FEELINGS
            if (feeling := FEELINGS.get(row[name])) is not None
        )


def _refusal(field: str, message: str) -> dict[str, object]:
    error = {"code": "VALIDATION_ERROR", "field": field, "message": message}
    return {"ok": False, "error": error}


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time(), UTC)


def _by_id(*collections: list[dict[str, object]]) -> dict[object, dict[str, object]]:
    return {row["id"]: row for rows in collections for row in rows}


FEELINGS = _by_id(CATALOG["curriculum"])
STRATEGIES = _by_id(CATALOG["strategies"], RETIRED_STRATEGIES)
LAYERS = _by_id(CATALOG["layers"])
PHASES = _by_id(CATALOG["phases"])
# A layer without feelings, like the one for strategies, isn't a mode.
MODES = {row["layer_id"] for row in CATALOG["curriculum"]}


def _zone(name: object) -> tzinfo | None:
    """Return the zone the watch last sent. The server says UTC for none."""
    if name in (None, "UTC"):
        return None
    try:
        return ZoneInfo(str(name))
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


@dataclass(frozen=True)
class Logged:
    """One check-in, and when it was on the clock of where it was logged."""

    row: Row
    at: datetime
    clock_known: bool

    @classmethod
    def read(cls, row: Row, zone: tzinfo | None) -> "Logged":
        """Place a check-in by its own offset, or else by the watch's zone."""
        offset = row["utc_offset_minutes"]
        if offset is not None:
            zone = timezone(timedelta(minutes=offset))
        moment = datetime.fromisoformat(row["created_at"])
        return cls(row, moment.astimezone(zone or UTC), zone is not None)

    def in_words(self) -> dict[str, object]:
        """Return what the person is told about it."""
        row = self.row
        told = {
            "entry_id": row["entry_id"],
            "logged_at": self.at.isoformat(timespec="minutes"),
            "feeling": _feeling(row["curriculum_id"]),
            "second_feeling": _feeling(row["secondary_curriculum_id"]),
            "strategy": _strategy(row),
            "logged_with": row["added_by"],
        }
        return told if self.clock_known else {**told, "note": IN_UTC}


def _feeling(curriculum_id: int | None) -> dict[str, object] | None:
    """Put a feeling in words, with its place on the wavelength."""
    if curriculum_id is None:
        return None
    row = FEELINGS.get(curriculum_id)
    if row is None:
        return {"feeling": UNKNOWN}
    return {
        "feeling": row["expression"],
        "mode": LAYERS[row["layer_id"]]["color"],
        "phase": PHASES[row["phase_id"]]["name"],
        "dosage": row["dosage"],
    }


def _strategy(row: Row) -> object:
    if row["own_strategy_id"] is not None:
        return OWN_STRATEGY
    if row["strategy_id"] is None:
        return None
    return STRATEGIES.get(row["strategy_id"], {"strategy": UNKNOWN})["strategy"]


def _read(search: Search) -> Iterator[Logged | None]:
    """Go through the journal, newest first. Ends with None if there is more."""
    journal, query, before = Journal(), search.query(), search.before
    for _ in range(PAGES_PER_CALL):
        page = journal.ask(
            "entries", query | ({} if before is None else {"before": before})
        )
        rows, more = page["entries"], page["more"]
        if not isinstance(rows, list) or (more and not rows):
            raise TypeError
        zone = _zone(page["time_zone"])
        for row in rows:
            yield Logged.read(row, zone)
            before = row["entry_id"]
        if not more:
            return
        if journal.out_of_time():
            break
    yield None


def list_check_ins(search: Search) -> dict[str, object]:
    """Return a page of someone's check-ins in words, or why it can't be read."""
    problem = unknown_id(search.layer_id, search.phase_id) or search.problem()
    if problem is not None:
        return problem
    try:
        return _page_of(search)
    except JournalError as error:
        return error.answer()
    except (KeyError, TypeError, ValueError, OverflowError):
        # Never repeat what was in it: it could hold a feeling.
        return JournalError(UNREADABLE).answer()


def read_history(days: int) -> dict[str, object]:
    """Return the numbers that the dashboard draws, or why they can't be read."""
    try:
        history = Journal().ask("history", {"days": str(days)})
    except JournalError as error:
        return error.answer()
    if not isinstance(history.get("empty"), bool):
        return JournalError(UNREADABLE).answer()
    return {**history, "version": 1, "goblin": "wavelength"}


def _page_of(search: Search) -> dict[str, object]:
    found: list[dict[str, object]] = []
    unplaced = 0
    last_seen: str | None = None
    for logged in _read(search):
        if logged is None or len(found) == search.limit:
            break
        last_seen = logged.row["entry_id"]
        if not search.covers(logged.at.date()):
            continue
        if search.wants(logged.row):
            found.append(logged.in_words())
        elif _has_unknown_feeling(logged.row):
            unplaced += 1
    else:
        last_seen = None
    answer: dict[str, object] = {"ok": True, "data": found, "next_before": last_seen}
    notes = []
    if last_seen is not None and len(found) < search.limit:
        notes.append(
            "Only part of the journal has been searched. Go on with next_before before "
            "saying how many there are."
        )
    if unplaced:
        notes.append(
            f"Left out because their feeling is no longer in the word list, so their "
            f"mode and phase aren't known: {unplaced}."
        )
    return {**answer, "note": " ".join(notes)} if notes else answer


def _has_unknown_feeling(row: Row) -> bool:
    ids = {row[name] for name in BOTH_FEELINGS} - {None}
    return not ids <= FEELINGS.keys()
