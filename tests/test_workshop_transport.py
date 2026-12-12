"""Contract for the shared, stateless Workshop MCP transport."""

import http.client
import importlib.util
import json
import os
import threading
import unittest
from http import HTTPStatus
from http.server import HTTPServer
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

GATEWAY = Path(__file__).resolve().parents[1] / "gateway.py"
spec = importlib.util.spec_from_file_location("workshop_transport", GATEWAY)
assert spec is not None
assert spec.loader is not None
gateway = importlib.util.module_from_spec(spec)
with patch.dict(
    os.environ,
    {
        "WORKSHOP_PRODUCT": "test",
        "WORKSHOP_COMMAND": "unused",
        "WORKSHOP_READ_TOOLS": "read",
        "WORKSHOP_SERVICE_KEY": "x" * 32,
        "CLERK_ISSUER": "https://issuer.example",
    },
):
    spec.loader.exec_module(gateway)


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
            patch.object(gateway, "authorize", return_value=("account", {"test:read"})),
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
