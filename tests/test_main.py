"""Tests for wavelength_goblin.main module."""

import pytest

from wavelength_goblin.main import main


def test_main_prints_greeting(capsys: pytest.CaptureFixture[str]) -> None:
    """Test that main prints the expected greeting."""
    main()

    assert capsys.readouterr().out == "Hello from wavelength-goblin!\n"
