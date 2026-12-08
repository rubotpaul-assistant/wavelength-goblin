#!/usr/bin/env bash
# Install the Swift quality tools with a checksum-pinned Periphery release.

set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "Error: Swift quality tools require macOS" >&2
    exit 2
fi

readonly PERIPHERY_VERSION="3.8.0"
# Public release checksum, not a credential.
readonly PERIPHERY_SHA256="a9c7bfb1483dde1f4b660bc64183161fde3b519b7392add51ec8fe8b846cf494"  # pragma: allowlist secret
readonly PERIPHERY_ARCHIVE="periphery-${PERIPHERY_VERSION}.artifactbundle.zip"
readonly PERIPHERY_URL="https://github.com/peripheryapp/periphery/releases/download/${PERIPHERY_VERSION}/${PERIPHERY_ARCHIVE}"
readonly INSTALL_DIR="${PERIPHERY_INSTALL_DIR:-/usr/local/bin}"

brew install swift-format swiftlint

temp_dir="$(mktemp -d)"
trap 'rm -rf "${temp_dir}"' EXIT

curl --fail --location --silent --show-error \
    --output "${temp_dir}/${PERIPHERY_ARCHIVE}" \
    "${PERIPHERY_URL}"

echo "${PERIPHERY_SHA256}  ${temp_dir}/${PERIPHERY_ARCHIVE}" | shasum --algorithm 256 --check
unzip -q "${temp_dir}/${PERIPHERY_ARCHIVE}" -d "${temp_dir}"
install -m 0755 \
    "${temp_dir}/periphery-${PERIPHERY_VERSION}.artifactbundle/periphery-${PERIPHERY_VERSION}-macos/bin/periphery" \
    "${INSTALL_DIR}/periphery"
install -m 0644 \
    "${temp_dir}/periphery-${PERIPHERY_VERSION}.artifactbundle/periphery-${PERIPHERY_VERSION}-macos/bin/libIndexStore.dylib" \
    "${INSTALL_DIR}/libIndexStore.dylib"

swift-format --version
swiftlint version
periphery version
