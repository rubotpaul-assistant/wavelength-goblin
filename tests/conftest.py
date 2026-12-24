"""A stand-in journal for every test that needs one."""

import http.client
from collections.abc import Iterator

import pytest

from tests.contract.stand_in import VISITOR, StandIn, running


@pytest.fixture
def journal(monkeypatch: pytest.MonkeyPatch) -> Iterator[StandIn]:
    """Give the goblin a pass to a stand-in journal, as the gateway does."""
    with running() as server:
        monkeypatch.setenv("WAVELENGTH_JOURNAL_URL", server.address)
        monkeypatch.setenv("WAVELENGTH_JOURNAL_PASS", VISITOR)
        # The stand-in has no certificate. The address must still say https.
        monkeypatch.setattr(http.client, "HTTPSConnection", http.client.HTTPConnection)
        yield server
