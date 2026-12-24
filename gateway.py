"""Streamable HTTP transport for an isolated Workshop stdio server."""

import asyncio
import base64
import contextlib
import fcntl
import hashlib
import hmac
import http.client
import json
import os
import re
import shlex
import socket
import subprocess
import tempfile
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

PRODUCT = os.environ["WORKSHOP_PRODUCT"]
ORIGIN = "https://geoffe-gallinger.com"
PATH = f"/workshop/{PRODUCT}-goblin/mcp"
METADATA = "/.well-known/oauth-protected-resource" + PATH
STATELESS = os.getenv("WORKSHOP_STATELESS") == "1"
READ_TOOLS = frozenset(os.environ["WORKSHOP_READ_TOOLS"].split(","))
COMMAND = shlex.split(os.environ["WORKSHOP_COMMAND"])
ISSUER = os.environ["CLERK_ISSUER"]
KEY = os.environ["WORKSHOP_SERVICE_KEY"]
MIN_KEY_LENGTH = 32
RpcMessage = dict[str, Any]
# The account service that checks every token. The token and the service key
# travel on this connection, so plain HTTP is accepted only for a service on
# Railway's private network; any other address must be HTTPS.
ACCOUNT_SERVICE = os.getenv(
    "CREEKMASONS_PRIVATE_ORIGIN", "http://creekmasons-auth.railway.internal:8080"
)
if (
    len(KEY) < MIN_KEY_LENGTH
    or not re.fullmatch(r"https://[a-zA-Z0-9.-]+", ISSUER)
    or not re.fullmatch(
        r"https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?"
        r"|http://[a-zA-Z0-9-]+\.railway\.internal(:[0-9]{1,5})?",
        ACCOUNT_SERVICE,
    )
):
    msg = "Workshop service authentication configuration is missing"
    raise RuntimeError(msg)
ACCOUNT = urlsplit(ACCOUNT_SERVICE)
ACCOUNT_HOST = ACCOUNT.hostname or ""
ACCOUNT_PORT = ACCOUNT.port  # Reading it here refuses a port that cannot exist.
# The WavelengthWatch server that keeps people's journals, and the key shared with
# it. Set neither and the tools are never given a pass.
JOURNAL_URL = os.getenv("WAVELENGTH_JOURNAL_URL", "")
JOURNAL_KEY = os.getenv("WAVELENGTH_JOURNAL_KEY", "")
if (JOURNAL_URL or JOURNAL_KEY) and (
    len(JOURNAL_KEY.strip()) < MIN_KEY_LENGTH
    or not re.fullmatch(r"https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?", JOURNAL_URL)
):
    msg = "The journal's address or key is missing or can't be used"
    raise RuntimeError(msg)
_ = urlsplit(JOURNAL_URL).port  # Reading it here refuses a port that cannot exist.
PASS_SECONDS = 60
# Set to 1 once Clerk knows the write permission. Asking for one that Clerk doesn't
# know would stop everyone from signing in, so reading can start without it.
JOURNAL_WRITES = os.getenv("WAVELENGTH_JOURNAL_WRITES") == "1"
READ_ONLY = STATELESS and not (JOURNAL_KEY and JOURNAL_WRITES)
SCOPES = [PRODUCT + ":read"] if READ_ONLY else [PRODUCT + ":read", PRODUCT + ":write"]
MAX_INPUT = 256 * 1024
CAPACITY = threading.BoundedSemaphore(12)
# The one page this server offers a chat to draw (MCP Apps). It holds no account
# data, but reading it still takes a grant, like everything else here.
PAGE = f"ui://{PRODUCT}-goblin/dashboard.html"
METHODS = frozenset(
    ("initialize", "tools/list", "tools/call", "resources/list", "resources/read")
)
VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}


class RequestError(Exception):
    """An HTTP rejection safe to expose without tool or account details."""

    def __init__(self, status: int) -> None:
        """Retain the public HTTP error status."""
        self.status = status


class Grant(NamedTuple):
    """What one checked token allows."""

    account: str
    scopes: set[str]
    # The person's own ID at Clerk, which their journal is kept under. Empty when
    # the account service doesn't say.
    person: str = ""


def account_grant(grant: RpcMessage) -> Grant:
    """Validate and reduce an authorization response to product-local scope."""
    subject = grant["account_id"]
    if (
        not isinstance(subject, str)
        or not subject
        or not isinstance(grant["scopes"], list)
    ):
        msg = "invalid grant"
        raise ValueError(msg)
    person = grant.get("clerk_user_id")
    if not isinstance(person, str) or not re.fullmatch(
        r"user_[a-zA-Z0-9]{1,64}", person
    ):
        person = ""
    return Grant(
        hashlib.sha256(subject.encode()).hexdigest(),
        set(grant["scopes"]).intersection(SCOPES),
        person,
    )


def text(raw: bytes) -> str:
    """Write bytes in base64url, without padding."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def journal_pass(person: str, *, may_write: bool, now: int) -> str:
    """Sign a pass to one person's journal, good for a minute."""
    claims = {
        "aud": "wavelength-journal",
        "sub": person,
        "scopes": ["read", "write"] if may_write else ["read"],
        "iat": now,
        "exp": now + PASS_SECONDS,
    }
    signed = "wavelength-pass-v1." + text(
        json.dumps(claims, separators=(",", ":")).encode()
    )
    digest = hmac.new(JOURNAL_KEY.encode(), signed.encode(), hashlib.sha256).digest()
    return f"{signed}.{text(digest)}"


def journal_access(message: RpcMessage, grant: Grant) -> dict[str, str]:
    """Return what a tool needs to open this person's journal, if it may."""
    if (
        not JOURNAL_KEY
        or not grant.person
        or PRODUCT + ":read" not in grant.scopes
        or message["method"] != "tools/call"
    ):
        return {}
    # A tool that only reads gets a pass that only reads, whoever asks.
    writes = message["params"]["name"] not in READ_TOOLS
    may_write = writes and PRODUCT + ":write" in grant.scopes
    return {
        "WAVELENGTH_JOURNAL_URL": JOURNAL_URL,
        "WAVELENGTH_JOURNAL_PASS": journal_pass(
            grant.person, may_write=may_write, now=int(time.time())
        ),
    }


def authorize(bearer: str) -> Grant:
    """Resolve a bearer token to an isolated account and product grants."""
    if not re.fullmatch(r"Bearer oat_[^\s]{1,4000}", bearer, re.IGNORECASE):
        raise RequestError(401)
    connect = (
        http.client.HTTPSConnection
        if ACCOUNT.scheme == "https"
        else http.client.HTTPConnection
    )
    client = connect(ACCOUNT_HOST, ACCOUNT_PORT, timeout=8)
    try:
        client.request(
            "POST",
            f"/api/internal/pilot/{PRODUCT}/authorize",
            body=b"",
            headers={"Authorization": bearer, "X-Creekmasons-Service-Key": KEY},
        )
        response = client.getresponse()
        if response.status != HTTPStatus.OK:
            raise RequestError(
                response.status if response.status in (401, 403) else 503
            )
        return account_grant(json.loads(response.read(16384)))
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        raise RequestError(503) from None
    finally:
        client.close()


async def exchange(
    directory: Path, message: RpcMessage, version: str, access: dict[str, str]
) -> RpcMessage:
    """Run one negotiated RPC exchange with a fresh stdio server."""
    # The tool process needs the account directory, runtime paths and its pass
    # only. It is never handed the key that signs passes.
    env = {
        name: os.environ[name]
        for name in ("PATH", "PYTHONPATH", "LANG")
        if name in os.environ
    }
    env.update(access, HOME=str(directory), WORKSHOP_DATA_DIR=str(directory))
    child = await asyncio.create_subprocess_exec(
        *COMMAND,
        cwd=directory,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        limit=4 * 1024 * 1024,
    )

    async def send(obj: RpcMessage) -> None:
        child.stdin.write(json.dumps(obj, separators=(",", ":")).encode() + b"\n")
        await child.stdin.drain()

    async def receive(request_id: int | str) -> RpcMessage:
        while line := await child.stdout.readline():
            answer = json.loads(line)
            if answer.get("id") == request_id and (
                "result" in answer or "error" in answer
            ):
                return answer
        msg = "no tool response"
        raise ValueError(msg)

    try:
        if message["method"] != "initialize":
            await send(
                {
                    "jsonrpc": "2.0",
                    "id": "_init",
                    "method": "initialize",
                    "params": {
                        "protocolVersion": version,
                        "capabilities": {},
                        "clientInfo": {"name": "workshop", "version": "1"},
                    },
                }
            )
            if "error" in await receive("_init"):
                msg = "initialization failed"
                raise ValueError(msg)
            await send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        await send(message)
        return await receive(message["id"])
    finally:
        if child.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                child.kill()
        await child.communicate()


def invoke(message: RpcMessage, grant: Grant, version: str) -> RpcMessage:
    """Serialize requests per account and limit adapter runtime."""
    access = journal_access(message, grant)
    with contextlib.ExitStack() as stack:
        if STATELESS:
            directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        else:
            directory = Path("/data") / grant.account
            directory.mkdir(mode=0o700, exist_ok=True)
            lock = stack.enter_context((directory / ".request.lock").open("a"))
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RequestError(429) from None
        try:
            return asyncio.run(
                asyncio.wait_for(exchange(directory, message, version, access), 20)
            )
        except (
            ValueError,
            TypeError,
            KeyError,
            OSError,
            RuntimeError,
            EOFError,
        ) as error:
            raise RequestError(503) from error


def names_other_page(message: RpcMessage) -> bool:
    """Say whether a read asks for anything but the dashboard page."""
    params = message.get("params")
    return message["method"] == "resources/read" and (
        not isinstance(params, dict) or params.get("uri") != PAGE
    )


class Handler(BaseHTTPRequestHandler):
    """Dispatch discovery and authenticated Workshop requests."""

    def log_message(self, *_args: object) -> None:
        """Keep request lines and tool payloads out of access logs."""

    def setup(self) -> None:
        """Limit the lifetime of a stalled client connection."""
        super().setup()
        self.connection.settimeout(12)

    def reply(self, status: int, obj: object = None, **headers: str) -> None:
        """Send one uncached response."""
        body = (
            json.dumps(obj, separators=(",", ":")).encode() if obj is not None else b""
        )
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if body:
            self.send_header("Content-Type", "application/json")
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def read_payload(self) -> object:
        """Read bounded JSON from a fixed-length or chunked request."""
        if self.headers.get_content_type() != "application/json":
            raise RequestError(415)
        encoding = self.headers.get("Transfer-Encoding")
        if encoding:
            if encoding.lower() != "chunked" or "Content-Length" in self.headers:
                raise RequestError(400)
            data = bytearray()
            while True:
                line = self.rfile.readline(128)
                if not re.fullmatch(rb"[0-9a-fA-F]{1,16}\r\n", line):
                    raise RequestError(400)
                size = int(line, 16)
                if size + len(data) > MAX_INPUT:
                    raise RequestError(413)
                data.extend(self.rfile.read(size))
                if self.rfile.read(2) != b"\r\n":
                    raise RequestError(400)
                if size == 0:
                    break
        else:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_INPUT:
                raise RequestError(413 if length > MAX_INPUT else 400)
            data = self.rfile.read(length)
        return json.loads(data)

    def dispatch(self) -> None:
        """Route public metadata and authorize MCP requests."""
        path = self.path.partition("?")[0]
        if path == "/healthz" and self.command in ("HEAD", "GET"):
            return self.reply(200, {"ok": True})
        if path == METADATA and self.command in ("HEAD", "GET"):
            return self.reply(
                200,
                {
                    "resource": ORIGIN + PATH,
                    "authorization_servers": [ISSUER],
                    "scopes_supported": SCOPES,
                    "bearer_methods_supported": ["header"],
                },
            )
        if path != PATH:
            raise RequestError(404)
        if self.headers.get("Origin", ORIGIN) != ORIGIN:
            raise RequestError(403)
        grant = authorize(self.headers.get("Authorization", ""))
        if not grant.scopes:
            raise RequestError(403)
        if self.command != "POST":
            return self.reply(405, Allow="POST")
        return self.serve_rpc(grant)

    def serve_rpc(self, grant: Grant) -> None:
        """Validate MCP request framing and process protocol-level methods."""
        version = self.headers.get("MCP-Protocol-Version", "2025-03-26")
        if version not in VERSIONS:
            raise RequestError(400)
        message = self.read_payload()
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            raise RequestError(400)
        method = message.get("method")
        if not isinstance(method, str):
            raise RequestError(400)
        if "id" not in message and method.startswith("notifications/"):
            return self.reply(202)
        rid = message.get("id")
        if type(rid) not in (int, str):
            raise RequestError(400)
        if method == "ping":
            return self.reply(200, {"jsonrpc": "2.0", "id": rid, "result": {}})
        if method not in METHODS:
            return self.reply(
                200,
                {
                    "jsonrpc": "2.0",
                    "id": rid,
                    "error": {"code": -32601, "message": "Method not found"},
                },
            )
        return self.serve_tool(message, grant, version)

    def serve_tool(self, message: RpcMessage, grant: Grant, version: str) -> None:
        """Enforce grants for calls and tool discovery."""
        scopes = grant.scopes
        method = message["method"]
        if method == "tools/call":
            params = message.get("params")
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                raise RequestError(400)
            required = PRODUCT + (":read" if params["name"] in READ_TOOLS else ":write")
            if required not in scopes:
                raise RequestError(403)
        if method.startswith("resources/"):
            if PRODUCT + ":read" not in scopes:
                raise RequestError(403)
            if names_other_page(message):
                error = {"code": -32002, "message": "Resource not found"}
                return self.reply(
                    200, {"jsonrpc": "2.0", "id": message["id"], "error": error}
                )
        result = invoke(message, grant, version)
        if method == "initialize" and "result" in result:
            result["result"]["capabilities"] = {"tools": {}, "resources": {}}
        if method == "resources/list" and "result" in result:
            listed = result["result"]["resources"]
            result["result"]["resources"] = [r for r in listed if r["uri"] == PAGE]
        if method == "tools/list" and "result" in result:
            listed = result["result"]["tools"]
            result["result"]["tools"] = [
                t
                for t in listed
                if PRODUCT + (":read" if t["name"] in READ_TOOLS else ":write")
                in scopes
            ]
        return self.reply(200, result)

    def handle_request(self) -> None:
        """Bound active requests and convert errors to safe responses."""
        if not CAPACITY.acquire(blocking=False):
            return self.reply(429, **{"Retry-After": "1"})
        try:
            self.dispatch()
        except RequestError as error:
            headers = {}
            if error.status == HTTPStatus.UNAUTHORIZED:
                headers["WWW-Authenticate"] = (
                    f'Bearer resource_metadata="{ORIGIN}{METADATA}", '
                    f'scope="{" ".join(SCOPES)}"'
                )
            self.reply(error.status, **headers)
        except (ValueError, RecursionError):
            self.reply(400)
        except (OSError, EOFError, RuntimeError, TypeError, KeyError):
            self.reply(503)
        finally:
            CAPACITY.release()


for verb in ("GET", "POST", "DELETE", "HEAD"):
    setattr(Handler, f"do_{verb}", Handler.handle_request)


class Server(ThreadingHTTPServer):
    """Listen on Railway IPv4 and private IPv6 networks."""

    address_family = socket.AF_INET6

    def server_bind(self) -> None:
        """Accept both address families on the IPv6 socket."""
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


if __name__ == "__main__":
    os.umask(0o077)
    Server(("::", int(os.getenv("PORT", "8080"))), Handler).serve_forever()
