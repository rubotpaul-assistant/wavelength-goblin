"""Someone's own check-ins, in their WavelengthWatch journal.

The gateway hands each tool call the journal's address and a pass that opens one
person's journal for a minute. Nothing is kept here. What the server answers is
described in backend/docs/journal-sync.md in Geoffe-Ga/WavelengthWatch.
"""

import http.client
import json
import os
import time as clock
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo
from http import HTTPStatus
from typing import Any
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from wavelength_goblin.catalog import CATALOG, RETIRED_STRATEGIES, unknown_id

# The gateway stops a call after 20 seconds, and then it can't say why. So the
# journal gets 14 in all, and may not keep a connection waiting longer than 5.
SECONDS_PER_CALL = 14
SECONDS_PER_WAIT = 5
LARGEST_ANSWER = 4 * 1024 * 1024
SERVER_PAGE = 200
PAGES_PER_CALL = 3
# Nowhere is further than this ahead of UTC, or behind it.
FURTHEST_AHEAD = timedelta(hours=14)
FURTHEST_BEHIND = timedelta(hours=12)
FIRST_DAY, LAST_DAY = date(2000, 1, 1), date(2100, 1, 1)

UNKNOWN = "no longer in the word list"
OWN_STRATEGY = "one you added on the watch"

BOTH_FEELINGS = ("curriculum_id", "secondary_curriculum_id")
IN_UTC = "Where this was logged isn't known, so the time is in UTC."

Row = dict[str, Any]
Names = dict[str, str]


NOT_CONNECTED = "NOT_CONNECTED"
NOT_ALLOWED = "NOT_ALLOWED"
TOO_MANY_REQUESTS = "TOO_MANY_REQUESTS"
UNREACHABLE = "UNREACHABLE"
UNREADABLE = "UNREADABLE"
PLACE_IS_GONE = "PLACE_IS_GONE"
NO_SUCH_CHECK_IN = "NO_SUCH_CHECK_IN"
UNSURE = "UNSURE"
# What the server says of an address that leads nowhere.
NOT_FOUND = {
    "There is no such entry to go on from.": PLACE_IS_GONE,
    "There is no such entry.": NO_SUCH_CHECK_IN,
    # What the server says when its journal is off.
    "Not Found": NOT_CONNECTED,
}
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
    NO_SUCH_CHECK_IN: "There is no such check-in. It may have been deleted.",
    UNSURE: (
        "The journal didn't say whether this was saved. List the check-ins around that "
        "time to see, before trying again."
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
            "Content-Type": "application/json",
        }
        self._stop_at = clock.monotonic() + SECONDS_PER_CALL
        self._own: list[Row] | None = None

    def out_of_time(self) -> bool:
        """Say whether it is too late to start anything new."""
        return clock.monotonic() >= self._stop_at

    def ask(self, path: str, query: dict[str, str] | None = None) -> Row:
        """Read one answer, or raise what went wrong."""
        target = f"{path}?{urlencode(query)}" if query else path
        return self._try_twice("GET", target, None)

    def own_strategies(self) -> list[Row]:
        """Return what the person added or kept, with the ones they removed."""
        if self._own is None:
            own = self.ask("strategies")["strategies"]
            if not isinstance(own, list):
                raise TypeError
            self._own = own
        return self._own

    def names_for(self, rows: list[Row]) -> Names:
        """Return the names of their own strategies, if any of these used one.

        A check-in says enough without the name, so failing to find it is no reason
        to say nothing.
        """
        if all(row["own_strategy_id"] is None for row in rows):
            return {}
        try:
            return {
                one["own_strategy_id"]: one["name"] for one in self.own_strategies()
            }
        except (JournalError, KeyError, TypeError):
            return {}

    def store(self, change: Row) -> str | None:
        """Send one change. Return None once it is stored, or why it wasn't."""
        if self.out_of_time():
            raise JournalError(UNREACHABLE)
        # The same bytes, with the same IDs, however often they are sent.
        body = json.dumps({"changes": [change]}).encode()
        try:
            answer = self._try_twice("POST", "sync", body)
            if change["change_id"] in answer["accepted"]:
                return None
            return str(answer["rejected"][0]["reason"])
        except JournalError as error:
            if error.code in (UNREACHABLE, UNREADABLE):
                raise JournalError(UNSURE) from None
            raise
        except (KeyError, IndexError, TypeError):
            raise JournalError(UNSURE) from None

    def _try_twice(self, method: str, path: str, body: bytes | None) -> Row:
        try:
            try:
                return self._send(method, path, body)
            except ConnectionError:
                return self._send_again(method, path, body)
        except (OSError, http.client.HTTPException):
            raise JournalError(UNREACHABLE) from None

    def _send_again(self, method: str, path: str, body: bytes | None) -> Row:
        """Send the same after a dropped connection, which does no harm."""
        try:
            return self._send(method, path, body)
        except JournalError:
            if body is None:
                raise
            # The first one may have been stored, whatever is said of this one.
            raise JournalError(UNSURE) from None

    def _send(self, method: str, path: str, body: bytes | None) -> Row:
        """Send one request, and stop waiting for it when the call's time is up.

        A connection's own limit starts over with every piece that arrives, so a
        slow journal could hold the call for much longer.
        """
        remaining = self._stop_at - clock.monotonic()
        if remaining <= 0:
            raise TimeoutError
        worker = ThreadPoolExecutor(max_workers=1)
        try:
            work = worker.submit(self._exchange, method, path, body)
            return work.result(timeout=remaining)
        finally:
            # Don't wait for one that is too slow. The gateway ends this process.
            worker.shutdown(wait=False)

    def _exchange(self, method: str, path: str, body: bytes | None) -> Row:
        client = http.client.HTTPSConnection(
            self._host, self._port, timeout=SECONDS_PER_WAIT
        )
        try:
            client.connect()
            # Finding the journal can be slow too. Never write after giving up.
            if self.out_of_time():
                raise TimeoutError
            client.request(method, f"/api/v2/journal/{path}", body, self._headers)
            response = client.getresponse()
            return understand(response, self._read(response))
        finally:
            client.close()

    @staticmethod
    def _read(response: http.client.HTTPResponse) -> bytes:
        raw = response.read(LARGEST_ANSWER + 1)
        if len(raw) > LARGEST_ANSWER:
            raise JournalError(UNREADABLE)
        if response.length:
            raise ConnectionResetError
        return raw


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
    # A host with no server behind it answers in words of its own.
    return NOT_FOUND.get(str(detail), UNREACHABLE)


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
            return refusal("from_date", "from_date must not be after to_date.")
        if self.layer_id is not None and self.layer_id not in MODES:
            return refusal("layer_id", "No feelings belong to this layer.")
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


def refusal(field: str, message: str) -> dict[str, object]:
    """Say which part of a request can't be used, before asking the journal."""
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


def zone_named(name: object) -> tzinfo | None:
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

    def in_words(self, names: Names) -> dict[str, object]:
        """Return what the person is told, with the names of their own strategies."""
        row = self.row
        told = {
            "entry_id": row["entry_id"],
            "logged_at": self.at.isoformat(timespec="minutes"),
            "feeling": _feeling(row["curriculum_id"]),
            "second_feeling": _feeling(row["secondary_curriculum_id"]),
            "strategy": _strategy(row, names),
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


def _strategy(row: Row, names: Names) -> object:
    if row["own_strategy_id"] is not None:
        return names.get(row["own_strategy_id"], OWN_STRATEGY)
    if row["strategy_id"] is None:
        return None
    return STRATEGIES.get(row["strategy_id"], {"strategy": UNKNOWN})["strategy"]


def _read(journal: Journal, search: Search) -> Iterator[Logged | None]:
    """Go through the journal, newest first. Ends with None if there is more."""
    query, before = search.query(), search.before
    for _ in range(PAGES_PER_CALL):
        page = journal.ask(
            "entries", query | ({} if before is None else {"before": before})
        )
        rows, more = page["entries"], page["more"]
        if not isinstance(rows, list) or (more and not rows):
            raise TypeError
        zone = zone_named(page["time_zone"])
        for row in rows:
            yield Logged.read(row, zone)
            before = row["entry_id"]
        if not more:
            return
        if journal.out_of_time():
            break
    yield None


def careful(act: Callable[[], dict[str, object]]) -> dict[str, object]:
    """Do something with the journal, and turn any failure into an answer."""
    try:
        return act()
    except JournalError as error:
        return error.answer()
    except (KeyError, TypeError, ValueError, OverflowError):
        # Never repeat what the journal said: it could hold a feeling.
        return JournalError(UNREADABLE).answer()


def list_check_ins(search: Search) -> dict[str, object]:
    """Return a page of someone's check-ins in words, or why it can't be read."""
    problem = unknown_id(search.layer_id, search.phase_id) or search.problem()
    if problem is not None:
        return problem
    return careful(lambda: _page_of(search))


def list_own_strategies(phase_id: int | None) -> dict[str, object]:
    """Return the strategies someone added or kept, or why they can't be read."""

    def act() -> dict[str, object]:
        own = [
            {
                "own_strategy_id": one["own_strategy_id"],
                "strategy": one["name"],
                "mode": one["color"],
                "phase": PHASES[one["phase_id"]]["name"],
            }
            for one in Journal().own_strategies()
            if not one["archived"] and phase_id in (None, one["phase_id"])
        ]
        return {"ok": True, "data": own}

    return unknown_id(None, phase_id) or careful(act)


def read_history(days: int) -> dict[str, object]:
    """Return the numbers that the dashboard draws, or why they can't be read."""

    def act() -> dict[str, object]:
        history = Journal().ask("history", {"days": str(days)})
        if not isinstance(history["empty"], bool):
            raise TypeError
        return {**history, "version": 1, "goblin": "wavelength"}

    return careful(act)


def _page_of(search: Search) -> dict[str, object]:
    journal = Journal()
    found: list[Logged] = []
    unplaced = 0
    last_seen: str | None = None
    for logged in _read(journal, search):
        if logged is None or len(found) == search.limit:
            break
        last_seen = logged.row["entry_id"]
        if not search.covers(logged.at.date()):
            continue
        if search.wants(logged.row):
            found.append(logged)
        elif _has_unknown_feeling(logged.row):
            unplaced += 1
    else:
        last_seen = None
    told = _in_words(journal, found)
    answer: dict[str, object] = {"ok": True, "data": told, "next_before": last_seen}
    partly = last_seen is not None and len(found) < search.limit
    return answer | _note(partly=partly, unplaced=unplaced)


def _in_words(journal: Journal, found: list[Logged]) -> list[dict[str, object]]:
    names = journal.names_for([logged.row for logged in found])
    return [logged.in_words(names) for logged in found]


def _note(*, partly: bool, unplaced: int) -> dict[str, object]:
    """Say what a count of these check-ins would miss, if anything."""
    notes = []
    if partly:
        notes.append(
            "Only part of the journal has been searched. Go on with next_before before "
            "saying how many there are."
        )
    if unplaced:
        notes.append(
            f"Left out because their feeling is no longer in the word list, so their "
            f"mode and phase aren't known: {unplaced}."
        )
    return {"note": " ".join(notes)} if notes else {}


def _has_unknown_feeling(row: Row) -> bool:
    ids = {row[name] for name in BOTH_FEELINGS} - {None}
    return not ids <= FEELINGS.keys()
