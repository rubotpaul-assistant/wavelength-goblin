"""Reading someone's own check-ins, against a stand-in for their journal."""

import http.client
import importlib
import json
import logging
from datetime import date
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import Any

import pytest

from tests.contract.stand_in import VISITOR, StandIn
from wavelength_goblin import journal as reader
from wavelength_goblin.journal import (
    SECONDS_PER_CALL,
    Search,
    list_check_ins,
    list_own_strategies,
    read_history,
)

COMMITMENT = {
    "feeling": "Commitment",
    "mode": "Beige",
    "phase": "Rising",
    "dosage": "Medicinal",
}
INSPIRATION = {**COMMITMENT, "feeling": "Inspiration", "mode": "Purple"}
BEIGE, PURPLE, ORANGE = 1, 2, 5
RISING, WITHDRAWAL, BOTTOMING_OUT = 1, 3, 5


def entry_id(number: int) -> str:
    """Return the ID of a recorded check-in."""
    return f"00000000-0000-4000-8000-{number:012d}"


def rows(search: Search) -> list[dict[str, Any]]:
    """Return the check-ins found, or fail with the reason."""
    answer = list_check_ins(search)
    assert answer["ok"], answer
    data = answer["data"]
    assert isinstance(data, list)
    return data


def numbers(search: Search) -> list[int]:
    """Say which recorded check-ins were found, in order."""
    return [int(row["entry_id"][-12:]) for row in rows(search)]


def error(search: Search | None = None) -> dict[str, str]:
    """Return why the journal couldn't be read. It must never look empty."""
    answer = list_check_ins(search or Search())
    assert answer["ok"] is False
    assert "data" not in answer
    problem = answer["error"]
    assert isinstance(problem, dict)
    return problem


def test_check_ins_read_in_words(journal: StandIn) -> None:
    """Say when, how it felt, what was done and where it was logged."""
    found = {row.pop("entry_id"): row for row in rows(Search())}

    assert list(found) == [entry_id(n) for n in (7, 6, 4, 3, 2, 1)]
    # Logged through the goblin, with a strategy that is no longer offered.
    assert found[entry_id(7)]["logged_with"] == "goblin"
    assert found[entry_id(7)]["strategy"] == "Baby Waterfall Conventions"
    assert found[entry_id(4)] == {
        "logged_at": "2026-01-06T20:15-08:00",
        "feeling": {
            "feeling": "Overlook Details",
            "mode": "Orange",
            "phase": "Withdrawal",
            "dosage": "Toxic",
        },
        "second_feeling": INSPIRATION,
        "strategy": "Dog walk",
        "logged_with": "watch",
    }
    assert found[entry_id(2)] == {
        "logged_at": "2026-01-05T23:30-08:00",
        "feeling": COMMITMENT,
        "second_feeling": None,
        "strategy": "Readjusting Posture",
        "logged_with": "watch",
    }
    # An old check-in that named no feeling is still a check-in.
    assert found[entry_id(3)]["feeling"] is None
    # Once for the check-ins, and once for the name of their own strategy.
    assert len(journal.asked) == 1 + 1


@pytest.mark.parametrize("status", [200, 429, 503])
def test_a_check_in_is_told_even_without_the_name_of_its_strategy(
    journal: StandIn, status: int
) -> None:
    """The name is a help. Going without it is better than no answer."""
    journal.strategies = {"detail": "not what was asked for"}
    journal.strategies_status = status
    told = {row["entry_id"]: row["strategy"] for row in rows(Search())}
    assert told[entry_id(4)] == "one you added on the watch"
    assert told[entry_id(2)] == "Readjusting Posture"


def test_names_are_asked_for_only_when_needed(journal: StandIn) -> None:
    """Most check-ins use a strategy that everyone has, or none."""
    rows(Search(to_date=date(2026, 1, 5)))
    assert len(journal.asked) == 1


def test_their_own_strategies_read_in_words(journal: StandIn) -> None:
    """Offer what they added or kept, and not what they removed."""
    answer = list_own_strategies(None)
    assert answer == {
        "ok": True,
        "data": [
            {
                "own_strategy_id": entry_id(900),
                "strategy": "Dog walk",
                "mode": "Green",
                "phase": "Peaking",
            },
            {
                "own_strategy_id": entry_id(901),
                "strategy": "Baby Waterfall Conventions",
                "mode": "Teal",
                "phase": "Bottoming Out",
            },
        ],
    }
    [only] = own_in(BOTTOMING_OUT)
    assert only["own_strategy_id"] == entry_id(901)
    assert own_in(WITHDRAWAL) == []
    assert list_own_strategies(99)["ok"] is False

    journal.strategies = {"strategies": []}
    assert list_own_strategies(None) == {"ok": True, "data": []}


def own_in(phase_id: int) -> list[dict[str, Any]]:
    """Return their own strategies of one phase."""
    found = list_own_strategies(phase_id)["data"]
    assert isinstance(found, list)
    return found


@pytest.mark.parametrize(
    ("instead", "code"),
    [
        ((503, b"", {}), "UNREACHABLE"),
        ((200, b"{}", {}), "UNREADABLE"),
        ((200, b'{"strategies": {}}', {}), "UNREADABLE"),
    ],
)
def test_strategies_that_cannot_be_read_never_look_like_none(
    journal: StandIn, instead: tuple[int, bytes, dict[str, str]], code: str
) -> None:
    """An empty list would say that they never added any."""
    journal.instead = instead
    answer = list_own_strategies(None)
    assert answer["ok"] is False
    problem = answer["error"]
    assert isinstance(problem, dict)
    assert problem["code"] == code


def test_an_old_check_in_uses_the_zone_of_the_watch(journal: StandIn) -> None:
    """The first check-in came without an offset."""
    oldest = rows(Search())[-1]
    assert oldest["logged_at"] == "2026-01-05T01:00-08:00"
    assert "note" not in oldest
    assert journal.asked


@pytest.mark.parametrize("zone", [None, "UTC", "Not/AZone", "../etc", "America"])
def test_a_time_with_no_place_to_go_by_says_it_is_in_utc(
    journal: StandIn, zone: str | None
) -> None:
    """The day could be wrong, so don't pass it off as their own clock."""
    journal.journal["time_zone"] = zone
    *others, oldest = rows(Search())
    assert oldest["logged_at"] == "2026-01-05T09:00+00:00"
    assert "UTC" in oldest["note"]
    assert not any("note" in row for row in others)


def test_what_is_not_in_the_word_list_says_so(journal: StandIn) -> None:
    """A newer list than this one may name things that aren't here yet."""
    journal.journal["entries"][0].update(curriculum_id=9999, strategy_id=9999)
    newest = rows(Search())[0]
    assert newest["feeling"] == {"feeling": "no longer in the word list"}
    assert newest["strategy"] == "no longer in the word list"


def test_a_search_says_what_it_could_not_place(journal: StandIn) -> None:
    """A check-in with an unknown feeling could be of any mode."""
    journal.journal["entries"][0]["curriculum_id"] = 9999
    answer = list_check_ins(Search(phase_id=RISING))
    assert "aren't known: 1." in str(answer["note"])
    assert numbers(Search(phase_id=RISING)) == [6, 4, 2, 1]
    # Nothing was left out of these, so there is nothing to say.
    assert "note" not in list_check_ins(Search())
    early = Search(phase_id=RISING, to_date=date(2026, 1, 6))
    assert "note" not in list_check_ins(early)


@pytest.mark.parametrize(
    ("search", "expected"),
    [
        # 2 and 1 are on January 5 where they were logged, though not in UTC.
        (Search(from_date=date(2026, 1, 5), to_date=date(2026, 1, 5)), [2, 1]),
        (Search(from_date=date(2026, 1, 9)), [7, 6]),
        # January 8 at 10:30 in UTC was already the 9th fourteen hours ahead.
        (Search(from_date=date(2026, 1, 8), to_date=date(2026, 1, 8)), []),
        (Search(to_date=date(2026, 1, 4)), []),
        (Search(from_date=date.min, to_date=date.max), [7, 6, 4, 3, 2, 1]),
        (Search(layer_id=PURPLE), [6, 4]),
        (Search(phase_id=RISING), [7, 6, 4, 2, 1]),
        (Search(layer_id=ORANGE, phase_id=WITHDRAWAL), [4]),
        # One feeling was Orange and the other Rising, but neither was both.
        (Search(layer_id=ORANGE, phase_id=RISING), []),
        (Search(layer_id=BEIGE, to_date=date(2026, 1, 5)), [2, 1]),
    ],
)
def test_filters(journal: StandIn, search: Search, expected: list[int]) -> None:
    """Days are local, and one feeling has to match the mode and the phase."""
    assert numbers(search) == expected
    assert journal.asked


@pytest.mark.parametrize("longest_page", [1, 2, 3, 200])
@pytest.mark.parametrize("limit", [1, 2, 5, 50])
@pytest.mark.parametrize("phase_id", [None, RISING])
def test_pages_lose_and_repeat_nothing(
    journal: StandIn, longest_page: int, limit: int, phase_id: int | None
) -> None:
    """Follow next_before to the end, however the journal cuts its pages."""
    journal.longest_page = longest_page
    found: list[str] = []
    before: str | None = None
    for _ in range(10):
        answer = list_check_ins(Search(phase_id=phase_id, limit=limit, before=before))
        data = answer["data"]
        assert isinstance(data, list)
        assert len(data) <= limit
        assert ("note" in answer) == (
            len(data) < limit and answer["next_before"] is not None
        )
        found += [row["entry_id"] for row in data]
        following = answer["next_before"]
        if following is None:
            break
        before = str(following)
    kept = (7, 6, 4, 3, 2, 1) if phase_id is None else (7, 6, 4, 2, 1)
    assert found == [entry_id(n) for n in kept]


def test_an_empty_journal_is_empty(journal: StandIn) -> None:
    """The one case that is an empty list."""
    journal.journal = {"time_zone": None, "entries": [], "more": False}
    assert list_check_ins(Search()) == {"ok": True, "data": [], "next_before": None}


@pytest.mark.parametrize(
    ("said", "code"),
    [
        ((401, b"{}"), "NOT_ALLOWED"),
        ((403, b"{}"), "NOT_ALLOWED"),
        ((404, b'{"detail": "Not Found"}'), "NOT_CONNECTED"),
        (
            (404, b'{"detail": "There is no such entry to go on from."}'),
            "PLACE_IS_GONE",
        ),
        # The host answers for a server that isn't there.
        ((404, b'{"message": "Application not found"}'), "UNREACHABLE"),
        ((404, b"[]"), "UNREACHABLE"),
        ((422, b'{"detail": "no"}'), "UNREADABLE"),
        ((500, b"Commitment"), "UNREACHABLE"),
        ((503, b""), "UNREACHABLE"),
        ((302, b"{}"), "UNREADABLE"),
        ((200, b"Commitment"), "UNREADABLE"),
        ((200, b"[]"), "UNREADABLE"),
        ((200, b"[" * 100_000), "UNREADABLE"),
        ((200, b"{}"), "UNREADABLE"),
        ((200, b'{"time_zone": "UTC", "entries": null, "more": false}'), "UNREADABLE"),
        ((200, b'{"time_zone": "UTC", "entries": "", "more": false}'), "UNREADABLE"),
        ((200, b'{"time_zone": "UTC", "entries": [], "more": true}'), "UNREADABLE"),
        (
            (200, b'{"time_zone": "UTC", "entries": [{"entry_id": "Commitment"}]}'),
            "UNREADABLE",
        ),
    ],
)
def test_each_failure_says_what_happened(
    journal: StandIn,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    said: tuple[int, bytes],
    code: str,
) -> None:
    """Never an empty list, and never what the journal said."""
    journal.instead = (*said, {})
    with caplog.at_level(logging.DEBUG):
        problem = error()
    assert problem["code"] == code
    told = json.dumps(problem) + caplog.text + "".join(capsys.readouterr())
    assert "Commitment" not in told
    assert VISITOR not in told


@pytest.mark.parametrize(
    ("wait", "words"),
    [("30", "in 30 seconds."), ("soon", "in a minute."), ("", "in a")],
)
def test_too_many_requests_says_how_long_to_wait(
    journal: StandIn, wait: str, words: str
) -> None:
    """Pass on the wait, and nothing else the header might say."""
    journal.instead = (429, b"{}", {"Retry-After": wait})
    problem = error()
    assert problem["code"] == "TOO_MANY_REQUESTS"
    assert words in problem["message"]


def test_a_dropped_connection_is_tried_once_more(journal: StandIn) -> None:
    """Reading twice does no harm, but don't keep at it."""
    journal.drops = 1
    assert rows(Search())
    journal.drops = 2
    assert error()["code"] == "UNREACHABLE"
    # The first list took three: one dropped, one answered and one for a name.
    assert (journal.drops, len(journal.asked)) == (0, 3 + 2)


def test_a_slow_journal_is_not_asked_twice(
    journal: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two waits could outlast the gateway, which would then say less."""

    def give_up(*_args: object, **_more: object) -> None:
        raise TimeoutError

    monkeypatch.setattr(http.client.HTTPConnection, "getresponse", give_up)
    assert error()["code"] == "UNREACHABLE"
    assert len(journal.asked) <= 1


def test_an_answer_cut_short_is_asked_for_again(journal: StandIn) -> None:
    """Half an answer says nothing. The second one is whole, or it isn't used."""
    journal.instead = (200, b"{}", {"Content-Length": "500"})
    assert error()["code"] == "UNREACHABLE"
    assert len(journal.asked) == len(("first", "second"))


def test_a_call_stops_when_its_time_is_up(
    journal: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """However the journal is slow, say so before the gateway gives up."""
    never = Event()
    done = Event()

    def wait_for_good(_response: object) -> None:
        never.wait()
        done.set()

    monkeypatch.setattr(reader, "SECONDS_PER_CALL", 0.05)
    monkeypatch.setattr(http.client.HTTPConnection, "getresponse", wait_for_good)
    assert error()["code"] == "UNREACHABLE"
    assert not done.is_set()
    never.set()
    assert done.wait(timeout=30)
    assert len(journal.asked) <= 1


def test_nothing_is_started_too_late(
    journal: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """There would be no time left for an answer."""
    monkeypatch.setattr(reader, "SECONDS_PER_CALL", 0)
    assert error()["code"] == "UNREACHABLE"
    assert journal.asked == []


def test_a_long_search_stops_in_time_and_says_so(
    journal: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What was found so far is still worth having."""
    journal.longest_page = 2
    now = [0]
    understand = reader.understand

    def understand_slowly(
        response: http.client.HTTPResponse, raw: bytes
    ) -> dict[str, Any]:
        now[0] = SECONDS_PER_CALL
        return understand(response, raw)

    monkeypatch.setattr(reader, "clock", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(reader, "understand", understand_slowly)
    answer = list_check_ins(Search())
    assert answer["ok"], answer
    assert answer["next_before"] == entry_id(6)
    assert "Only part" in str(answer["note"])


def test_nothing_is_listening(journal: StandIn) -> None:
    """A journal that is down can't be reached, which isn't the same as empty."""
    journal.server_close()
    assert error()["code"] == "UNREACHABLE"


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("WAVELENGTH_JOURNAL_PASS", ""),
        ("WAVELENGTH_JOURNAL_URL", ""),
        # Never send a pass over a connection that others can read.
        ("WAVELENGTH_JOURNAL_URL", "http://127.0.0.1"),
    ],
)
def test_without_a_journal_it_says_so(
    journal: StandIn, monkeypatch: pytest.MonkeyPatch, setting: str, value: str
) -> None:
    """The word list is all there is, and nothing is sent anywhere."""
    monkeypatch.setenv(setting, value)
    assert error()["code"] == "NOT_CONNECTED"
    assert journal.asked == []


@pytest.mark.parametrize(
    "search",
    [
        Search(layer_id=99),
        # Strategies and Clear Light, which no feeling belongs to.
        Search(layer_id=0),
        Search(layer_id=10),
        Search(phase_id=99),
        Search(from_date=date(2026, 1, 2), to_date=date(2026, 1, 1)),
    ],
)
def test_a_search_that_makes_no_sense_is_refused(
    journal: StandIn, search: Search
) -> None:
    """An empty list would look like an answer."""
    assert error(search)["code"] == "VALIDATION_ERROR"
    assert journal.asked == []


CONTRACT = Path(__file__).parent / "contract"


def fits_the_schema(answer: object) -> bool:
    """Check an answer the way the page's authors would."""
    schema = json.loads((CONTRACT / "history-schema.json").read_text("utf-8"))
    checker = importlib.import_module("jsonschema").Draft202012Validator
    checker.check_schema(schema)
    return bool(checker(schema).is_valid(answer))


def test_the_history_is_the_journals_own(journal: StandIn) -> None:
    """Add only what the page needs to know which goblin it draws."""
    history = read_history(90)
    sample = json.loads((CONTRACT / "history-sample.json").read_text("utf-8"))
    assert history == sample
    assert fits_the_schema(history)
    assert journal.asked == [{"days": "90"}]


def test_the_schema_notices_what_does_not_belong(journal: StandIn) -> None:
    """A name, a note or a missing part has to show."""
    history = read_history(90)
    assert not fits_the_schema({**history, "notes": ["a private word"]})
    assert not fits_the_schema({**history, "hours": [0] * 23})
    assert not fits_the_schema({**history, "empty": True})
    assert not fits_the_schema({key: history[key] for key in ("version", "empty")})
    assert journal.asked


def test_an_empty_history_says_so_and_no_more(journal: StandIn) -> None:
    """Nothing logged yet isn't a failure."""
    journal.history = {"empty": True, "time_zone": "UTC"}
    history = read_history(365)
    assert history == {
        "version": 1,
        "goblin": "wavelength",
        "empty": True,
        "time_zone": "UTC",
    }
    assert fits_the_schema(history)


@pytest.mark.parametrize(
    ("said", "code"),
    [
        ((401, b"{}"), "NOT_ALLOWED"),
        ((404, b'{"detail": "Not Found"}'), "NOT_CONNECTED"),
        ((503, b"{}"), "UNREACHABLE"),
        ((200, b"{}"), "UNREADABLE"),
        ((200, b'{"empty": null}'), "UNREADABLE"),
    ],
)
def test_a_history_that_cannot_be_read_is_never_empty(
    journal: StandIn, said: tuple[int, bytes], code: str
) -> None:
    """The page would otherwise draw a year without a check-in."""
    journal.instead = (*said, {})
    history = read_history(365)
    assert "empty" not in history
    assert history["ok"] is False
    assert history["error"] == {"code": code, "message": reader.MESSAGES[code]}
