"""A small journal server that answers as WavelengthWatch's does.

entries.json and history-sample.json are what the real server answered for made-up
check-ins, the second one as the goblin passes it on. The rules are those in its
backend/docs/journal-sync.md: newest first, ``from`` included, ``to`` not, and
``before`` names the last entry of the page before.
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
VISITOR = "made-up-visitor"  # What a pass is here. It is only compared.


class StandIn(HTTPServer):
    """One person's journal, and what was asked of it."""

    def __init__(self) -> None:
        """Start with the recorded check-ins, in pages as long as asked for."""
        super().__init__(("127.0.0.1", 0), Handler)
        self.journal: dict[str, Any] = json.loads(ENTRIES.read_text("utf-8"))
        self.history: dict[str, Any] = json.loads(HISTORY.read_text("utf-8"))
        # The goblin adds these two.
        del self.history["version"], self.history["goblin"]
        self.longest_page = 200
        self.asked: list[dict[str, str]] = []
        self.drops = 0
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
        elif address.path != "/api/v2/journal/entries":
            status, body = HTTPStatus.NOT_FOUND, {"detail": "Not Found"}
        else:
            status, body = self.server.page(query)
        self.answer(status, json.dumps(body).encode(), {})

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
