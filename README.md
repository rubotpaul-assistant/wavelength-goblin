# Wavelength Goblin

A quality-gated starter for the Wavelength Goblin watchOS application, with a
small Python companion package. The repository treats reproducible local checks
and pull-request CI as part of the product: Python and Swift each have one
canonical quality-gate script shared by developers and GitHub Actions.

## Requirements

- Python 3.11 or 3.12
- Xcode with Swift 5.9 or newer
- `swift-format`, SwiftLint, and Periphery for the Swift quality gate

## Development

Create a virtual environment and install the Python development dependencies:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

Run the full Python gate:

```bash
./scripts/python/check-all.sh
```

On macOS, run the full Swift gate:

```bash
brew install swift-format swiftlint peripheryapp/periphery/periphery
./scripts/swift/check-all.sh
```

Both gates enforce formatting, linting, tests, security checks, and at least
90% test coverage. Python also enforces strict type checking and complexity
limits; Swift includes dead-code analysis with Periphery.

## Current behavior

The watchOS application renders a minimal greeting while the product behavior
is being designed. The Python companion exposes a versioned package and a
smoke-testable command entry point.
