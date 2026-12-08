"""Tests for wavelength_goblin.main module."""

from typing import Protocol

from wavelength_goblin.main import main


class CaptureResult(Protocol):
    """Captured output returned by pytest's capture fixture."""

    out: str


class CaptureFixture(Protocol):
    """Narrow interface used from pytest's capture fixture."""

    def readouterr(self) -> CaptureResult:
        """Return output captured since the previous read."""


def test_main_prints_greeting(capsys: CaptureFixture) -> None:
    """Test that main prints the expected greeting."""
    main()

    assert capsys.readouterr().out == "Hello from wavelength-goblin!\n"
