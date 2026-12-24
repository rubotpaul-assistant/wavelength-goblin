#!/usr/bin/env python3
"""Rebuild the goblin's word list from a WavelengthWatch commit.

Usage, from this repository, with WavelengthWatch checked out beside it:

    git -C ../WavelengthWatch archive HEAD backend/tools/data |
        python3 scripts/python/build-catalog.py

Git writes the commit's ID into the archive, so the list always names the commit
it came from. Writes wavelength_goblin/catalog.json. Never edit that file by hand:
a test compares it with the fingerprint this script leaves in it.
"""

import csv
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path
from typing import BinaryIO

CATALOG = Path(__file__).resolve().parents[2] / "wavelength_goblin" / "catalog.json"
REPOSITORY = "Geoffe-Ga/WavelengthWatch"
DIRECTORY = "backend/tools/data"
FILES = ("layer.csv", "phase.csv", "strategy.csv", "curriculum.csv")

Row = dict[str, object]


def read_archive(stream: BinaryIO) -> tuple[dict[str, bytes], str]:
    """Take the four source files and the commit's ID out of a Git archive."""
    with tarfile.open(fileobj=io.BytesIO(stream.read())) as archive:
        revision = archive.pax_headers.get("comment", "")
        if not revision:
            sys.exit("Make the archive from a commit, as in this script's usage.")
        sources = {}
        for name in FILES:
            file = archive.extractfile(f"{DIRECTORY}/{name}")
            if file is None:
                sys.exit(f"{name} is not a file in this archive.")
            sources[name] = file.read()
    return sources, revision


def rows(raw: bytes) -> list[dict[str, str]]:
    """Read one source file, skipping its byte order mark."""
    return list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))


def strategy(row: dict[str, str]) -> Row:
    """Keep what names a strategy and places it."""
    return {
        "id": int(row["id"]),
        "strategy": row["strategy"].strip(),
        "layer_id": int(row["layer_id"]),
        "color_layer_id": int(row["color_layer_id"]),
        "phase_id": int(row["phase_id"]),
    }


def collect(sources: dict[str, bytes]) -> dict[str, list[Row]]:
    """Turn the four source files into the lists the goblin bundles."""
    strategies = rows(sources["strategy.csv"])
    return {
        "layers": [
            {"id": int(row["id"])}
            | {key: row[key].strip() for key in ("color", "title", "subtitle")}
            for row in rows(sources["layer.csv"])
        ],
        "phases": [
            {"id": int(row["id"]), "name": row["name"].strip()}
            for row in rows(sources["phase.csv"])
        ],
        "strategies": [strategy(row) for row in strategies if row["retired"] == "0"],
        # No longer offered. Past check-ins still name them.
        "retired_strategies": [
            strategy(row) for row in strategies if row["retired"] != "0"
        ],
        "curriculum": [
            {
                "id": int(row["id"]),
                "layer_id": int(row["stage_id"]),
                "phase_id": int(row["phase_id"]),
                "dosage": row["dosage"].strip(),
                "expression": row["expression"].strip(),
            }
            for row in rows(sources["curriculum.csv"])
        ],
    }


def fingerprint(bundle: dict[str, object]) -> str:
    """Sum up everything in the list, so that a hand edit shows."""
    canonical = json.dumps(bundle, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def main() -> None:
    """Rebuild the word list from the archive on standard input."""
    sources, revision = read_archive(sys.stdin.buffer)
    collections = collect(sources)
    bundle: dict[str, object] = {
        **collections,
        "source": {
            "repository": REPOSITORY,
            "revision": revision,
            "directory": DIRECTORY,
            "sha256": {
                name: hashlib.sha256(raw).hexdigest() for name, raw in sources.items()
            },
        },
    }
    catalog = {**bundle, "fingerprint": fingerprint(bundle)}
    text = json.dumps(catalog, indent=2, ensure_ascii=False)
    CATALOG.write_text(text + "\n", encoding="utf-8")
    print(
        f"revision {revision}: {len(collections['strategies'])} strategies, "
        f"{len(collections['retired_strategies'])} retired, "
        f"{len(collections['curriculum'])} feelings"
    )


if __name__ == "__main__":
    main()
