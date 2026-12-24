"""Logging, correcting and deleting, against a stand-in for the journal."""

import http.client
import json
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from tests.contract.stand_in import StandIn
from wavelength_goblin import journal as reader
from wavelength_goblin import logbook
from wavelength_goblin.journal import Search, list_check_ins

COMMITMENT, INSPIRATION, AMBITION = 1, 2, 4
POSTURE, LEARNING, RETIRED = 1, 6, 7
BY_THE_GOBLIN = "00000000-0000-4000-8000-000000000007"
BY_THE_WATCH = "00000000-0000-4000-8000-000000000006"
DOG_WALK = "00000000-0000-4000-8000-000000000900"
KEPT_ONE = "00000000-0000-4000-8000-000000000901"
REMOVED = "00000000-0000-4000-8000-000000000902"
NAMELESS = "one you added on the watch"
NOW = datetime(2026, 1, 10, 5, 14, 30, tzinfo=UTC)
PACIFIC = timezone(timedelta(hours=-8))
AT_NOON = datetime.fromisoformat("2026-01-09T12:00")


@pytest.fixture(autouse=True)
def _now(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stop the clock."""
    stopped = SimpleNamespace(now=NOW.astimezone)
    monkeypatch.setattr(logbook, "datetime", stopped)


def data(answer: dict[str, object]) -> dict[str, Any]:
    """Return what was saved, or fail with the reason."""
    assert answer["ok"], answer
    saved = answer["data"]
    assert isinstance(saved, dict)
    return saved


def refused(answer: dict[str, object]) -> str:
    """Return the code of an error."""
    assert answer["ok"] is False
    error = answer["error"]
    assert isinstance(error, dict)
    # Whoever reads this has to know whether to try again.
    told = "Nothing was changed." in error["message"]
    assert told == (error["code"] != "UNSURE")
    return str(error["code"])


def newest() -> dict[str, Any]:
    """Read the newest check-in back from the journal."""
    found = list_check_ins(Search(limit=1))["data"]
    assert isinstance(found, list)
    return dict(found[0])


def test_log_now(journal: StandIn) -> None:
    """Say what was saved, the way the list says it."""
    saved = data(logbook.log({"curriculum_id": COMMITMENT, "strategy_id": POSTURE}))
    assert saved == newest()
    assert saved["logged_at"] == "2026-01-09T21:14-08:00"
    assert saved["feeling"]["feeling"] == "Commitment"
    assert saved["second_feeling"] is None
    assert saved["strategy"] == "Readjusting Posture"
    assert saved["logged_with"] == "goblin"
    [change] = journal.sent[0]["changes"]
    assert change["utc_offset_minutes"] == int(timedelta(hours=-8).total_seconds() / 60)
    assert change["initiated_by"] == "self"


@pytest.mark.parametrize(
    ("said", "zone", "read"),
    [
        (AT_NOON, "America/Los_Angeles", "2026-01-09T12:00-08:00"),
        (AT_NOON.replace(tzinfo=UTC), "America/Los_Angeles", "2026-01-09T12:00+00:00"),
        (AT_NOON.replace(tzinfo=PACIFIC), "UTC", "2026-01-09T12:00-08:00"),
        (None, "UTC", "2026-01-10T05:14+00:00"),
    ],
)
def test_the_time_is_on_their_own_clock(
    journal: StandIn, said: datetime | None, zone: str, read: str
) -> None:
    """Use the offset that was said, or else the zone of the watch."""
    journal.journal["time_zone"] = zone
    saved = data(logbook.log({"curriculum_id": AMBITION, "logged_at": said}))
    assert saved["logged_at"] == read
    # Now is certain, but not where: say so, and guess no offset.
    unknown = said is None
    assert ("note" in saved) == unknown
    [change] = journal.sent[0]["changes"]
    assert (change["utc_offset_minutes"] is None) == unknown


def test_a_time_that_could_be_anywhere_is_asked_about(journal: StandIn) -> None:
    """Noon where? Guessing would put it on the wrong day for some."""
    journal.journal["time_zone"] = None
    answer = logbook.log({"curriculum_id": AMBITION, "logged_at": AT_NOON})
    assert refused(answer) == "VALIDATION_ERROR"
    assert journal.sent == []


@pytest.mark.parametrize(
    "said",
    [
        {"curriculum_id": 9999},
        {"curriculum_id": 1, "strategy_id": 1, "own_strategy_id": DOG_WALK},
        {"curriculum_id": COMMITMENT, "second_curriculum_id": 9999},
        {"curriculum_id": COMMITMENT, "strategy_id": 9999},
        # Past check-ins still name it, but it is no longer offered.
        {"curriculum_id": COMMITMENT, "strategy_id": RETIRED},
    ],
)
def test_only_what_the_catalog_offers_can_be_logged(
    journal: StandIn, said: dict[str, Any]
) -> None:
    """Refuse before anything is sent."""
    assert refused(logbook.log(said)) == "VALIDATION_ERROR"
    assert refused(logbook.correct(BY_THE_GOBLIN, said)) == "VALIDATION_ERROR"
    assert (journal.asked, journal.sent) == ([], [])


@pytest.mark.parametrize(
    "said",
    [
        {},
        {"curriculum_id": None},
        {"second_curriculum_id": INSPIRATION, "strategy_id": POSTURE},
    ],
)
def test_a_check_in_says_something(journal: StandIn, said: dict[str, Any]) -> None:
    """A feeling or a strategy, and never a second feeling without a first."""
    assert refused(logbook.log(said)) == "VALIDATION_ERROR"
    assert (journal.asked, journal.sent) == ([], [])


def test_a_strategy_may_be_logged_on_its_own(journal: StandIn) -> None:
    """No feeling is made up to go with it."""
    saved = data(logbook.log({"strategy_id": POSTURE}))
    assert saved == newest()
    assert (saved["feeling"], saved["strategy"]) == (None, "Readjusting Posture")
    [change] = journal.sent[0]["changes"]
    assert change["curriculum_id"] is None

    felt = data(logbook.correct(saved["entry_id"], {"curriculum_id": COMMITMENT}))
    assert felt["feeling"]["feeling"] == "Commitment"


def test_a_check_in_is_never_emptied(journal: StandIn) -> None:
    """Without a feeling, the strategy is all there is. Delete it instead."""
    alone = data(logbook.log({"strategy_id": POSTURE}))["entry_id"]
    emptied = logbook.correct(alone, {}, frozenset({"strategy_id"}))
    assert refused(emptied) == "VALIDATION_ERROR"
    unplaced = logbook.correct(alone, {"second_curriculum_id": INSPIRATION})
    assert refused(unplaced) == "VALIDATION_ERROR"
    assert len(journal.sent) == 1


@pytest.mark.parametrize(
    ("chosen", "name", "strategy_id", "own_strategy_id"),
    [
        (DOG_WALK, "Dog walk", None, DOG_WALK),
        # The journal knows one that the app used to offer by its number.
        (KEPT_ONE, "Baby Waterfall Conventions", RETIRED, None),
    ],
)
def test_their_own_strategies_can_be_logged(
    journal: StandIn,
    chosen: str,
    name: str,
    strategy_id: int | None,
    own_strategy_id: str | None,
) -> None:
    """The watch offers these beside everyone's, so the goblin does too."""
    saved = data(logbook.log({"curriculum_id": COMMITMENT, "own_strategy_id": chosen}))
    assert saved == newest()
    assert saved["strategy"] == name
    # Once to find it, and not again to name it. The last one is newest() looking.
    assert journal.paths.count("strategies") == (1 if strategy_id else 1 + 1)
    corrected = data(logbook.correct(BY_THE_GOBLIN, {"own_strategy_id": chosen}))
    assert corrected["strategy"] == name
    for sent in journal.sent:
        [change] = sent["changes"]
        assert change["strategy_id"] == strategy_id
        assert change["own_strategy_id"] == own_strategy_id


@pytest.mark.parametrize(
    ("status", "name"),
    [(200, "Dog walk"), (429, NAMELESS), (503, NAMELESS)],
)
def test_a_change_never_waits_for_a_name(
    journal: StandIn, status: int, name: str
) -> None:
    """The name only helps to say what was done, so it is looked up afterwards."""
    journal.one(BY_THE_GOBLIN)[1]["entry"].update(own_strategy_id=DOG_WALK)
    journal.strategies_status = status
    corrected = logbook.correct(BY_THE_GOBLIN, {"curriculum_id": COMMITMENT})
    assert data(corrected)["strategy"] == name
    first = [path for path in journal.paths if not path.startswith("entries")]
    assert first[:2] == ["sync", "strategies"]
    assert data(logbook.delete(BY_THE_GOBLIN))["deleted"]["strategy"] == name
    assert len(journal.sent) == 1 + 1


@pytest.mark.parametrize("chosen", [REMOVED, BY_THE_WATCH])
def test_a_strategy_that_is_not_theirs_to_choose_is_refused(
    journal: StandIn, chosen: str
) -> None:
    """One they removed is no longer offered, on the watch or here."""
    said = {"curriculum_id": COMMITMENT, "own_strategy_id": chosen}
    assert refused(logbook.log(said)) == "VALIDATION_ERROR"
    assert refused(logbook.correct(BY_THE_GOBLIN, said)) == "VALIDATION_ERROR"
    assert journal.sent == []


def test_a_lost_answer_never_logs_twice(journal: StandIn) -> None:
    """The journal had stored it. The second try carries the same IDs."""
    before = len(journal.journal["entries"])
    journal.answers_to_lose = 1
    data(logbook.log({"curriculum_id": COMMITMENT}))
    first, second = journal.sent
    assert first == second
    assert len(journal.journal["entries"]) == before + 1


def test_without_an_answer_it_does_not_say_either_way(journal: StandIn) -> None:
    """It may be there. The person looks before logging it again."""
    journal.answers_to_lose = 2
    assert refused(logbook.log({"curriculum_id": COMMITMENT})) == "UNSURE"
    assert newest()["feeling"]["feeling"] == "Commitment"


@pytest.mark.parametrize("second_answer", [401, 404, 429, 500])
def test_a_refused_second_try_says_nothing_of_the_first(
    journal: StandIn, second_answer: int
) -> None:
    """The first was stored. Calling this a failure would log it twice."""
    before = len(journal.journal["entries"])
    journal.answers_to_lose = 1
    journal.after_losing = (second_answer, b'{"detail": "Not Found"}')
    assert refused(logbook.log({"curriculum_id": COMMITMENT})) == "UNSURE"
    assert len(journal.journal["entries"]) == before + 1


def test_nothing_is_written_after_giving_up(
    journal: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Finding the journal took too long, and the person was already told."""
    connected = http.client.HTTPConnection.connect
    now = [0]

    def connect_slowly(client: http.client.HTTPConnection) -> None:
        connected(client)
        if journal.asked:
            now[0] = reader.SECONDS_PER_CALL

    monkeypatch.setattr(reader, "clock", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(http.client.HTTPConnection, "connect", connect_slowly)
    assert refused(logbook.log({"curriculum_id": COMMITMENT})) == "UNSURE"
    assert journal.sent == []


@pytest.mark.parametrize(
    ("said", "code"),
    [
        ((401, b"{}"), "NOT_ALLOWED"),
        ((403, b"{}"), "NOT_ALLOWED"),
        ((429, b"{}"), "TOO_MANY_REQUESTS"),
        ((500, b"{}"), "UNSURE"),
        ((200, b"{"), "UNSURE"),
        ((200, b"{}"), "UNSURE"),
        ((200, b'{"accepted": [], "rejected": []}'), "UNSURE"),
        ((200, b'{"accepted": [], "rejected": [{"reason": "new"}]}'), "UNREADABLE"),
    ],
)
def test_a_failure_is_never_taken_for_saved(
    journal: StandIn, said: tuple[int, bytes], code: str
) -> None:
    """Whatever it is about, the answer isn't a check-in."""
    journal.instead_of_storing = said
    changes = {"curriculum_id": COMMITMENT}
    for answer in (
        logbook.log(changes),
        logbook.correct(BY_THE_GOBLIN, changes),
        logbook.delete(BY_THE_GOBLIN),
    ):
        assert refused(answer) == code


def test_a_correction_changes_only_what_was_said(journal: StandIn) -> None:
    """Everything else goes back as it was, or the journal would empty it."""
    old = dict(journal.one(BY_THE_GOBLIN)[1]["entry"])
    saved = data(logbook.correct(BY_THE_GOBLIN, {"second_curriculum_id": INSPIRATION}))
    assert saved == newest()
    assert journal.one(BY_THE_GOBLIN)[1]["entry"] == {
        **old,
        "secondary_curriculum_id": INSPIRATION,
    }

    data(logbook.correct(BY_THE_GOBLIN, {}, frozenset({"second_curriculum_id"})))
    assert journal.one(BY_THE_GOBLIN)[1]["entry"] == old


def test_a_new_strategy_takes_the_place_of_their_own(journal: StandIn) -> None:
    """A check-in has one strategy, whichever kind it is."""
    row = journal.one(BY_THE_GOBLIN)[1]["entry"]
    row.update(strategy_id=None, own_strategy_id=BY_THE_WATCH)
    kept = data(logbook.correct(BY_THE_GOBLIN, {"curriculum_id": COMMITMENT}))
    # Someone else's, as far as this journal knows.
    assert kept["strategy"] == NAMELESS
    saved = data(logbook.correct(BY_THE_GOBLIN, {"strategy_id": LEARNING}))
    assert saved["strategy"] == "Learning"
    assert (
        data(logbook.correct(BY_THE_GOBLIN, {"strategy_id": None}))["strategy"] is None
    )


def test_a_corrected_time_keeps_the_clock_it_was_on(journal: StandIn) -> None:
    """They mean noon where they were, not where the watch is now."""
    journal.journal["time_zone"] = "Europe/Paris"
    saved = data(logbook.correct(BY_THE_GOBLIN, {"logged_at": AT_NOON}))
    assert saved["logged_at"] == "2026-01-09T12:00-08:00"

    row = journal.one(BY_THE_GOBLIN)[1]["entry"]
    row["utc_offset_minutes"] = None
    saved = data(logbook.correct(BY_THE_GOBLIN, {"logged_at": AT_NOON}))
    assert saved["logged_at"] == "2026-01-09T12:00+01:00"

    journal.one(BY_THE_GOBLIN)[1]["entry"]["utc_offset_minutes"] = None
    journal.journal["time_zone"] = "UTC"
    answer = logbook.correct(BY_THE_GOBLIN, {"logged_at": AT_NOON})
    assert refused(answer) == "VALIDATION_ERROR"


def test_a_corrected_time_follows_the_clocks_at_home(journal: StandIn) -> None:
    """The clocks went forward on March 8. The evening after is in summer time."""
    row = journal.one(BY_THE_GOBLIN)[1]["entry"]
    assert row["utc_offset_minutes"] == timedelta(hours=-8).total_seconds() / 60
    evening = datetime.fromisoformat("2026-03-09T21:00")
    saved = data(logbook.correct(BY_THE_GOBLIN, {"logged_at": evening}))
    assert saved["logged_at"] == "2026-03-09T21:00-07:00"


def test_a_correction_that_says_nothing_is_refused(journal: StandIn) -> None:
    """There would be nothing to tell the person."""
    assert refused(logbook.correct(BY_THE_GOBLIN, {})) == "VALIDATION_ERROR"
    both = logbook.correct(
        BY_THE_GOBLIN, {"strategy_id": LEARNING}, frozenset({"strategy_id"})
    )
    assert refused(both) == "VALIDATION_ERROR"
    own = logbook.correct(
        BY_THE_GOBLIN, {"own_strategy_id": DOG_WALK}, frozenset({"strategy_id"})
    )
    assert refused(own) == "VALIDATION_ERROR"
    assert journal.asked == []


def test_delete_says_what_is_gone(journal: StandIn) -> None:
    """The person sees that it was the right one."""
    was = newest()
    assert data(logbook.delete(BY_THE_GOBLIN)) == {"deleted": was}
    assert newest()["entry_id"] == BY_THE_WATCH
    assert refused(logbook.delete(BY_THE_GOBLIN)) == "NO_SUCH_CHECK_IN"
    assert len(journal.sent) == 1


def test_the_watch_keeps_its_own(journal: StandIn) -> None:
    """Send the person to the watch, and change nothing."""
    before = json.dumps(journal.journal)
    # That it is the watch's matters more than what was asked of it.
    changes = {"curriculum_id": COMMITMENT, "own_strategy_id": REMOVED}
    assert refused(logbook.correct(BY_THE_WATCH, changes)) == "NOT_ADDED_HERE"
    assert refused(logbook.delete(BY_THE_WATCH)) == "NOT_ADDED_HERE"
    assert json.dumps(journal.journal) == before
    assert journal.sent == []


def test_the_journal_has_the_last_word(journal: StandIn) -> None:
    """Pass on a refusal in words. Nothing was stored."""
    long_ago = datetime(2019, 1, 1, tzinfo=UTC)
    said = {"curriculum_id": COMMITMENT, "logged_at": long_ago}
    assert refused(logbook.log(said)) == "BAD_DATE"
    assert len(journal.sent) == 1
