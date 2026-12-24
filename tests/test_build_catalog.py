"""The bundled word list comes from WavelengthWatch, never from a hand edit."""

import importlib.util
import io
import json
import sys
import tarfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from wavelength_goblin.catalog import BUNDLE, CATALOG, RETIRED_STRATEGIES

SCRIPT = Path(__file__).parents[1] / "scripts" / "python" / "build-catalog.py"
LISTS = ("layers", "phases", "strategies", "retired_strategies", "curriculum")
REVISION = "a" * 40
SOURCES = {
    "layer.csv": "\ufeffid,color,title,subtitle\r\n1,Beige,INHABIT,(Do)\r\n",
    "phase.csv": "id,name\n5,Restoration\n",
    "strategy.csv": (
        "id,strategy,layer_id,color_layer_id,phase_id,retired\n"
        "1,Taking a Nap,0,1,5,0\n"
        '2,"Drinking tea, slowly",0,1,5,1\n'
    ),
    "curriculum.csv": "id,stage_id,phase_id,dosage,expression\n7,1,5,Toxic,Caf\u00e9\n",
}


@pytest.fixture
def script() -> ModuleType:
    """Load the script, whose name can't be imported."""
    spec = importlib.util.spec_from_file_location("build_catalog", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def archive(revision: str | None = REVISION) -> io.BytesIO:
    """Make what git archive writes for one commit."""
    raw = io.BytesIO()
    headers = {} if revision is None else {"comment": revision}
    with tarfile.open(
        fileobj=raw, mode="w", format=tarfile.PAX_FORMAT, pax_headers=headers
    ) as tar:
        for name, text in SOURCES.items():
            data = text.encode()
            entry = tarfile.TarInfo(f"backend/tools/data/{name}")
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    raw.seek(0)
    return raw


def test_the_bundled_list_was_not_edited_by_hand(script: ModuleType) -> None:
    """Any change to a word, an ID, the order or the source breaks the fingerprint."""
    bundle = {key: value for key, value in BUNDLE.items() if key != "fingerprint"}
    assert script.fingerprint(bundle) == BUNDLE["fingerprint"]
    for changed in (
        {"phases": BUNDLE["phases"][::-1]},
        {"source": {**BUNDLE["source"], "revision": REVISION}},
    ):
        assert script.fingerprint({**bundle, **changed}) != BUNDLE["fingerprint"]


def test_retired_strategies_can_be_named_but_are_not_offered() -> None:
    """Every ID means one thing, whether it is still offered or not."""
    offered = {row["id"] for row in CATALOG["strategies"]}
    retired = {row["id"] for row in RETIRED_STRATEGIES}
    assert (len(offered), len(retired)) == (150, 17)
    assert not offered & retired
    assert "retired_strategies" not in CATALOG


def test_a_commit_becomes_the_list(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Keep the IDs, split off what is retired, and name the commit."""
    written = tmp_path / "catalog.json"
    monkeypatch.setattr(script, "CATALOG", written)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=archive()))

    script.main()

    built = json.loads(written.read_text("utf-8"))
    place = {"layer_id": 0, "color_layer_id": 1, "phase_id": 5}
    assert {name: built[name] for name in LISTS} == {
        "layers": [{"id": 1, "color": "Beige", "title": "INHABIT", "subtitle": "(Do)"}],
        "phases": [{"id": 5, "name": "Restoration"}],
        "strategies": [{"id": 1, "strategy": "Taking a Nap", **place}],
        "retired_strategies": [{"id": 2, "strategy": "Drinking tea, slowly", **place}],
        "curriculum": [
            {
                "id": 7,
                "layer_id": 1,
                "phase_id": 5,
                "dosage": "Toxic",
                "expression": "Caf\u00e9",
            }
        ],
    }
    assert built["source"]["revision"] == REVISION
    assert set(built["source"]["sha256"]) == set(SOURCES)
    assert capsys.readouterr().out == (
        f"revision {REVISION}: 1 strategies, 1 retired, 1 feelings\n"
    )


def test_an_archive_of_no_commit_is_refused(script: ModuleType) -> None:
    """Without a commit, no one could tell where the list came from."""
    with pytest.raises(SystemExit, match="from a commit"):
        script.read_archive(archive(None))
