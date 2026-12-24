"""A small journal server that answers as WavelengthWatch's does.

entries.json, strategies.json and history-sample.json are what the real server
answered for made-up check-ins, the last one as the goblin passes it on. The rules
are those in its backend/docs/journal-sync.md: newest first, ``from`` included,
``to`` not, and ``before`` names the last entry of the page before. A change counts
once for its ID, and the goblin may change only what it added.
"""

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

ENTRIES = Path(__file__).with_name("entries.json")
HISTORY = Path(__file__).with_name("history-sample.json")
STRATEGIES = Path(__file__).with_name("strategies.json")
FIELDS = {
    "created_at",
    "utc_offset_minutes",
    "curriculum_id",
    "secondary_curriculum_id",
    "strategy_id",
    "own_strategy_id",
    "initiated_by",
}
VISITOR = "made-up-visitor"  # What a pass is here. It is only compared.


class StandIn(HTTPServer):
    """One person's journal, and what was asked of it."""

    def __init__(self) -> None:
        """Start with the recorded check-ins, in pages as long as asked for."""
        super().__init__(("127.0.0.1", 0), Handler)
        self.journal: dict[str, Any] = json.loads(ENTRIES.read_text("utf-8"))
        self.history: dict[str, Any] = json.loads(HISTORY.read_text("utf-8"))
        self.strategies: dict[str, Any] = json.loads(STRATEGIES.read_text("utf-8"))
        self.strategies_status: int = HTTPStatus.OK
        # The goblin adds these two.
        del self.history["version"], self.history["goblin"]
        self.longest_page = 200
        self.asked: list[dict[str, str]] = []
        self.paths: list[str] = []
        self.sent: list[dict[str, Any]] = []
        self.stored: set[str] = set()
        self.drops = 0
        self.answers_to_lose = 0
        self.instead_of_storing: tuple[int, bytes] | None = None
        self.after_losing: tuple[int, bytes] | None = None
        self.instead: tuple[int, bytes, dict[str, str]] | None = None

    @property
    def address(self) -> str:
        """Return where it is, as the gateway would say it."""
        return f"https://127.0.0.1:{self.server_port}"

    def page(self, query: dict[str, str]) -> tuple[int, dict[str, Any]]:
        """Return the entries asked for, as the real server picks them."""
        rows = self.journal["entries"]
        if "before" in query:
            ids = [row["entry_id"] for row in rows]
            if query["before"] not in ids:
                detail = "There is no such entry to go on from."
                return HTTPStatus.NOT_FOUND, {"detail": detail}
            rows = rows[ids.index(query["before"]) + 1 :]
        for name, fits in (("from", datetime.__le__), ("to", datetime.__gt__)):
            if name in query:
                edge = datetime.fromisoformat(query[name])
                rows = [r for r in rows if fits(edge, _moment(r))]
        size = min(int(query["limit"]), self.longest_page)
        more = len(rows) > size
        return HTTPStatus.OK, {**self.journal, "entries": rows[:size], "more": more}

    def one(self, entry_id: str) -> tuple[int, dict[str, Any]]:
        """Return one entry as it stands."""
        for row in self.journal["entries"]:
            if row["entry_id"] == entry_id:
                zone = self.journal["time_zone"]
                return HTTPStatus.OK, {"time_zone": zone, "entry": row}
        return HTTPStatus.NOT_FOUND, {"detail": "There is no such entry."}

    def take(self, changes: list[dict[str, Any]]) -> dict[str, Any]:
        """Store what the goblin may change, once for each change's ID."""
        accepted, rejected = [], []
        for index, change in enumerate(changes):
            reason = self._refusal(change)
            if reason is None:
                self._store(change)
                accepted.append(change["change_id"])
            else:
                refused = {"index": index, "change_id": change["change_id"]}
                rejected.append({**refused, "reason": reason})
        return {"accepted": accepted, "rejected": rejected, "changes": []}

    def _refusal(self, change: dict[str, Any]) -> str | None:
        put = change["kind"] == "put"
        if set(change) != {"kind", "change_id", "entry_id"} | (
            FIELDS if put else set()
        ):
            return "malformed"
        if put and not "2020" <= change["created_at"][:4] <= "2100":
            return "bad_date"
        status, found = self.one(change["entry_id"])
        if status == HTTPStatus.OK and found["entry"]["added_by"] != "goblin":
            return "not_added_here"
        return None

    def _store(self, change: dict[str, Any]) -> None:
        if change["change_id"] in self.stored:
            return
        self.stored.add(change["change_id"])
        rows = self.journal["entries"]
        rows[:] = [row for row in rows if row["entry_id"] != change["entry_id"]]
        if change["kind"] == "put":
            row = {name: change[name] for name in ("entry_id", *FIELDS)}
            rows.append({**row, "added_by": "goblin"})
            rows.sort(key=_moment, reverse=True)


def _moment(row: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(row["created_at"])


class Handler(BaseHTTPRequestHandler):
    """Answer one request."""

    server: StandIn

    def log_message(self, *_args: object) -> None:
        """Keep the tests quiet."""

    def do_GET(self) -> None:
        """Check the pass, then answer, or do what the test set up instead."""
        address = urlsplit(self.path)
        query = {name: values[0] for name, values in parse_qs(address.query).items()}
        self.server.asked.append(query)
        self.server.paths.append(address.path.removeprefix("/api/v2/journal/"))
        if self.server.drops:
            self.server.drops -= 1
            return
        if self.server.instead is not None:
            self.answer(*self.server.instead)
            return
        status: int
        if self.headers["Authorization"] != f"Bearer {VISITOR}":
            status, body = HTTPStatus.UNAUTHORIZED, {"detail": "Sign in."}
        elif address.path == "/api/v2/journal/history":
            status, body = HTTPStatus.OK, self.server.history
        elif address.path == "/api/v2/journal/strategies":
            status, body = self.server.strategies_status, self.server.strategies
        elif address.path.startswith("/api/v2/journal/entries/"):
            status, body = self.server.one(address.path.rpartition("/")[2])
        elif address.path != "/api/v2/journal/entries":
            status, body = HTTPStatus.NOT_FOUND, {"detail": "Not Found"}
        else:
            status, body = self.server.page(query)
        self.answer(status, json.dumps(body).encode(), {})

    def do_POST(self) -> None:
        """Take the changes sent, and answer unless the test drops the answer."""
        length = int(self.headers["Content-Length"])
        sent = json.loads(self.rfile.read(length))
        self.server.sent.append(sent)
        self.server.paths.append("sync")
        if self.server.instead_of_storing is not None:
            self.answer(*self.server.instead_of_storing, {})
            return
        assert self.headers["Authorization"] == f"Bearer {VISITOR}"
        assert self.headers["Content-Type"] == "application/json"
        assert self.path == "/api/v2/journal/sync"
        said = self.server.take(sent["changes"])
        if self.server.answers_to_lose:
            self.server.answers_to_lose -= 1
            self.server.instead_of_storing = self.server.after_losing
            return
        self.answer(HTTPStatus.OK, json.dumps(said).encode(), {})

    def answer(self, status: int, body: bytes, headers: dict[str, str]) -> None:
        """Send one answer."""
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        if "Content-Length" not in headers:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def running() -> Iterator[StandIn]:
    """Run the stand-in for one test."""
    server = StandIn()
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
