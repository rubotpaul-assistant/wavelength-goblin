"""Contract for the shared, stateless Workshop MCP transport."""

import base64
import hashlib
import http.client
import importlib.util
import json
import os
import shlex
import sys
import threading
import unittest
from collections.abc import Mapping
from http import HTTPStatus
from http.server import HTTPServer
from pathlib import Path
from types import ModuleType
from typing import ClassVar
from unittest.mock import MagicMock, patch

import pytest

GATEWAY = Path(__file__).resolve().parents[1] / "gateway.py"
ACCOUNT_SERVICE = "CREEKMASONS_PRIVATE_ORIGIN"
SIGNER = "WAVELENGTH_JOURNAL_KEY"
ENVIRONMENT = {
    "WORKSHOP_PRODUCT": "test",
    "WORKSHOP_COMMAND": "unused",
    "WORKSHOP_READ_TOOLS": "read",
    "WORKSHOP_SERVICE_KEY": "x" * 32,
    "CLERK_ISSUER": "https://issuer.example",
}
GRANT = {"account_id": "account", "scopes": ["test:read", "other:read"]}
SENT = ("POST", "/api/internal/pilot/test/authorize")
HEADERS = {
    "Authorization": "Bearer oat_token",
    "X-Creekmasons-Service-Key": "x" * 32,
}


def load(account_service: str | None = None, **settings: str) -> ModuleType:
    """Start gateway.py as a deployment with these variables would."""
    spec = importlib.util.spec_from_file_location("workshop_transport", GATEWAY)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ENVIRONMENT):
        for name in (
            ACCOUNT_SERVICE,
            "WAVELENGTH_JOURNAL_URL",
            "WAVELENGTH_JOURNAL_WRITES",
            SIGNER,
        ):
            os.environ.pop(name, None)
        os.environ.update(settings)
        if account_service is not None:
            os.environ[ACCOUNT_SERVICE] = account_service
        spec.loader.exec_module(module)
    return module


def answering(grant: Mapping[str, object]) -> MagicMock:
    """Stand in for a connection class whose service answers with a grant."""
    connection = MagicMock()
    response = connection.return_value.getresponse.return_value
    response.status = HTTPStatus.OK
    response.read.return_value = json.dumps(grant).encode()
    return connection


gateway = load()


class TransportTests(unittest.TestCase):
    """Check public discovery and authenticated dispatch over real HTTP."""

    server: ClassVar[HTTPServer]
    thread: ClassVar[threading.Thread]

    @classmethod
    def setUpClass(cls) -> None:
        """Start an isolated local gateway."""
        cls.server = gateway.Server(("::1", 0), gateway.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        """Stop the gateway and wait for its serving thread."""
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(
        self, method: str, path: str, payload: object = None
    ) -> tuple[int, dict[str, str], bytes]:
        """Return the status, headers, and response bytes for a test request."""
        conn = http.client.HTTPConnection("::1", self.server.server_port, timeout=5)
        try:
            conn.request(
                method, path, json.dumps(payload), {"Content-Type": "application/json"}
            )
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def test_discovery_and_challenge(self) -> None:
        """Advertise the resource and challenge unauthorized callers."""
        status, _, body = self.request("GET", gateway.METADATA)
        assert status == HTTPStatus.OK
        assert json.loads(body)["resource"] == gateway.ORIGIN + gateway.PATH
        status, headers, _ = self.request("POST", gateway.PATH)
        assert status == HTTPStatus.UNAUTHORIZED
        assert gateway.METADATA in headers["WWW-Authenticate"]

    def test_read_grant_filters_tools_and_rejects_write_before_dispatch(self) -> None:
        """Read-only scopes filter discovery and prevent writes."""
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        result = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {"tools": [{"name": "read"}, {"name": "write"}]},
        }
        with (
            patch.object(
                gateway,
                "authorize",
                return_value=gateway.Grant("account", {"test:read"}),
            ),
            patch.object(gateway, "invoke", return_value=result) as invoke,
        ):
            status, _, body = self.request("POST", gateway.PATH, request)
            assert status == HTTPStatus.OK
            assert json.loads(body)["result"]["tools"] == [{"name": "read"}]
            request.update(method="tools/call", params={"name": "write"})
            assert (
                self.request("POST", gateway.PATH, request)[0] == HTTPStatus.FORBIDDEN
            )
            assert invoke.call_count == 1

    def test_a_reader_can_open_the_dashboard_page_and_no_other(self) -> None:
        """List and read one page; anything else stays closed."""
        page, other = {"uri": gateway.PAGE}, {"uri": "file:///data/other"}
        listed = {"jsonrpc": "2.0", "id": 1, "result": {"resources": [page, other]}}
        request = {"jsonrpc": "2.0", "id": 1, "method": "resources/list"}
        with (
            patch.object(
                gateway,
                "authorize",
                return_value=gateway.Grant("account", {"test:read"}),
            ),
            patch.object(gateway, "invoke", return_value=listed) as invoke,
        ):
            _, _, body = self.request("POST", gateway.PATH, request)
            assert json.loads(body)["result"]["resources"] == [page]
            request["method"] = "resources/read"
            for params in (other, {}, None):
                _, _, body = self.request(
                    "POST", gateway.PATH, {**request, "params": params}
                )
                assert "error" in json.loads(body)
            assert invoke.call_count == 1
            self.request("POST", gateway.PATH, {**request, "params": page})
            assert invoke.call_args.args[0]["params"] == page

    def test_the_page_needs_the_read_scope(self) -> None:
        """A grant without read cannot open the page."""
        request = {"jsonrpc": "2.0", "id": 1, "method": "resources/list"}
        with (
            patch.object(
                gateway, "authorize", return_value=gateway.Grant("a", {"test:write"})
            ),
            patch.object(gateway, "invoke") as invoke,
        ):
            status, _, _ = self.request("POST", gateway.PATH, request)
            assert status == HTTPStatus.FORBIDDEN
            invoke.assert_not_called()

    def test_the_handshake_offers_tools_and_the_page(self) -> None:
        """Advertise only what this endpoint serves."""
        request = {"jsonrpc": "2.0", "id": 1, "method": "initialize"}
        result = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {"capabilities": {"logging": {}}},
        }
        with (
            patch.object(
                gateway, "authorize", return_value=gateway.Grant("a", {"test:read"})
            ),
            patch.object(gateway, "invoke", return_value=result),
        ):
            _, _, body = self.request("POST", gateway.PATH, request)
            offered = json.loads(body)["result"]["capabilities"]
            assert offered == {"tools": {}, "resources": {}}


class AccountServiceTests(unittest.TestCase):
    """Check which account service the gateway asks, and over what."""

    def authorize(
        self, module: ModuleType, tls: MagicMock, plain: MagicMock
    ) -> tuple[str, set[str]]:
        """Authorize one token with both connection classes replaced."""
        with (
            patch.object(http.client, "HTTPSConnection", tls),
            patch.object(http.client, "HTTPConnection", plain),
        ):
            grant = module.authorize("Bearer oat_token")
        return grant.account, grant.scopes

    def test_default_is_the_private_service_in_the_same_environment(self) -> None:
        """Left alone, call the private address the gateway always called."""
        tls, plain = MagicMock(), answering(GRANT)
        account, scopes = self.authorize(load(), tls, plain)
        plain.assert_called_once_with(
            "creekmasons-auth.railway.internal", 8080, timeout=8
        )
        tls.assert_not_called()
        plain.return_value.request.assert_called_once_with(
            *SENT, body=b"", headers=HEADERS
        )
        assert account == hashlib.sha256(b"account").hexdigest()
        assert scopes == {"test:read"}

    def test_a_public_service_is_called_over_tls(self) -> None:
        """An HTTPS origin is called over TLS and never in the clear."""
        tls, plain = answering(GRANT), MagicMock()
        account, scopes = self.authorize(load("https://auth.example"), tls, plain)
        tls.assert_called_once_with("auth.example", None, timeout=8)
        plain.assert_not_called()
        tls.return_value.request.assert_called_once_with(
            *SENT, body=b"", headers=HEADERS
        )
        assert account == hashlib.sha256(b"account").hexdigest()
        assert scopes == {"test:read"}

    def test_a_port_in_the_address_is_used(self) -> None:
        """A port named in the origin is the port that is called."""
        tls, plain = answering(GRANT), MagicMock()
        self.authorize(load("https://auth.example:18443"), tls, plain)
        tls.assert_called_once_with("auth.example", 18443, timeout=8)
        tls, plain = MagicMock(), answering(GRANT)
        self.authorize(load("http://other.railway.internal:3000"), tls, plain)
        plain.assert_called_once_with("other.railway.internal", 3000, timeout=8)

    def test_refuses_to_start_with_an_address_that_could_expose_the_key(self) -> None:
        """Only HTTPS, or plain HTTP on the private network, may carry the key."""
        for address in (
            "",
            "auth.example",
            "http://auth.example",
            "http://railway.internal.example",
            "http://auth.railway.internal.example",
            "ftp://auth.example",
            "https://auth.example/",
            "https://auth.example/path",
            "https://auth.example?next=1",
            "https://auth.example#part",
            "https://user:password@auth.example",
            "https://auth.example:port",
            "https://auth.example\n",
        ):
            with (
                self.subTest(address=address),
                pytest.raises(RuntimeError, match="configuration is missing"),
            ):
                load(address)

    def test_refuses_to_start_with_a_port_that_cannot_exist(self) -> None:
        """A port above the highest one stops the gateway at start."""
        with pytest.raises(ValueError, match="Port out of range"):
            load("https://auth.example:99999")


EXAMPLE = json.loads(
    (Path(__file__).parent / "contract" / "goblin-pass.json").read_text("utf-8")
)
JOURNAL = {"WAVELENGTH_JOURNAL_URL": "https://journal.example", SIGNER: EXAMPLE["key"]}
PERSON = EXAMPLE["person"]
CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "read"}}
# A tool that answers every message with what the gateway put in its environment.
TOOL = """
import json, os, sys
for line in sys.stdin:
    message = json.loads(line)
    if "id" in message:
        print(json.dumps({"id": message["id"], "result": dict(os.environ)}), flush=True)
"""


class JournalPassTests(unittest.TestCase):
    """Check who gets a pass to a journal, and what it says."""

    def access(
        self, answer: Mapping[str, object], message: Mapping[str, object] = CALL
    ) -> dict[str, str]:
        """Return what a tool is given when the account service gives an answer."""
        module = load(**JOURNAL)
        with patch.object(module.time, "time", return_value=EXAMPLE["issued_at"] + 0.9):
            access: dict[str, str] = module.journal_access(
                message, module.account_grant(answer)
            )
        return access

    def test_the_pass_is_the_one_the_journal_reads(self) -> None:
        """Match the shared example byte for byte."""
        assert self.access({**GRANT, "clerk_user_id": PERSON}) == {
            "WAVELENGTH_JOURNAL_URL": "https://journal.example",
            "WAVELENGTH_JOURNAL_PASS": EXAMPLE["pass"],
        }

    def test_only_a_writing_tool_for_someone_who_may_write_can_write(self) -> None:
        """Say what the person allowed this goblin, and no more than a tool needs."""
        for scopes, tool, allowed in (
            (["test:read"], "write", ["read"]),
            (["test:read", "other:write"], "write", ["read"]),
            (["test:read", "test:write"], "read", ["read"]),
            (["test:read", "test:write"], "write", ["read", "write"]),
        ):
            grant = {"account_id": "a", "scopes": scopes, "clerk_user_id": PERSON}
            access = self.access(grant, {**CALL, "params": {"name": tool}})
            body = access["WAVELENGTH_JOURNAL_PASS"].split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
            assert claims["scopes"] == allowed

    def test_someone_who_may_not_read_gets_no_pass(self) -> None:
        """Every pass can read, so writing alone isn't enough for one."""
        grant = {"account_id": "a", "scopes": ["test:write"], "clerk_user_id": PERSON}
        assert self.access(grant, {**CALL, "params": {"name": "write"}}) == {}

    def test_no_pass_without_a_person_to_make_it_for(self) -> None:
        """Without a Clerk user ID, the word list still works and no more."""
        assert self.access(GRANT) == {}
        for person in (None, 7, "", "org_test", "user_", "user_a\n", "user_a.b"):
            with self.subTest(person=person):
                assert self.access({**GRANT, "clerk_user_id": person}) == {}

    def test_only_a_tool_call_gets_a_pass(self) -> None:
        """Listing the tools or drawing the page opens nothing."""
        for method in ("initialize", "tools/list", "resources/list", "resources/read"):
            message = {**CALL, "method": method}
            assert self.access({**GRANT, "clerk_user_id": PERSON}, message) == {}

    def test_the_tool_gets_the_pass_and_never_the_key(self) -> None:
        """Run a real tool process and look at everything it was given."""
        command = {"WORKSHOP_COMMAND": shlex.join([sys.executable, "-c", TOOL])}
        for journal, expected in (
            (JOURNAL, {"WAVELENGTH_JOURNAL_URL", "WAVELENGTH_JOURNAL_PASS"}),
            ({}, set()),
        ):
            module = load(**journal, **command, WORKSHOP_STATELESS="1")
            grant = module.account_grant({**GRANT, "clerk_user_id": PERSON})
            with patch.dict(os.environ, {**ENVIRONMENT, **JOURNAL}):
                given = module.invoke(CALL, grant, "2025-06-18")["result"]
            assert {name for name in given if "JOURNAL" in name} == expected
            assert JOURNAL[SIGNER] not in json.dumps(given)
            assert "WORKSHOP_SERVICE_KEY" not in given

    def test_writing_is_offered_only_once_it_is_switched_on(self) -> None:
        """Ask Clerk for a permission it knows, or no one can sign in."""
        read, write = "test:read", "test:write"
        for settings, scopes in (
            ({}, [read]),
            ({"WAVELENGTH_JOURNAL_WRITES": "1"}, [read]),
            (JOURNAL, [read]),
            ({**JOURNAL, "WAVELENGTH_JOURNAL_WRITES": "0"}, [read]),
            ({**JOURNAL, "WAVELENGTH_JOURNAL_WRITES": "1"}, [read, write]),
        ):
            module = load(**settings, WORKSHOP_STATELESS="1")
            assert scopes == module.SCOPES
            answer = {"account_id": "a", "scopes": [read, write]}
            assert module.account_grant(answer).scopes == set(scopes)
        # A goblin that keeps its own data has always offered both.
        assert [read, write] == load().SCOPES

    def test_refuses_to_start_with_half_a_journal(self) -> None:
        """Say so at the start, and never with the key in the message."""
        for changed in (
            {"WAVELENGTH_JOURNAL_URL": ""},
            {SIGNER: ""},
            {SIGNER: "k" * 31},
            {SIGNER: " " * 32},
            {"WAVELENGTH_JOURNAL_URL": "http://journal.example"},
            {"WAVELENGTH_JOURNAL_URL": "https://journal.example/path"},
            {"WAVELENGTH_JOURNAL_URL": "https://user:word@journal.example"},
            {"WAVELENGTH_JOURNAL_URL": "https://journal.example\n"},
        ):
            with (
                self.subTest(changed=changed),
                pytest.raises(RuntimeError, match="journal") as refusal,
            ):
                load(**{**JOURNAL, **changed})
            assert "kkkk" not in str(refusal.value)
