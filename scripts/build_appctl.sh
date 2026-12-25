#!/usr/bin/env bash
set -euo pipefail
: "${PS5_PAYLOAD_SDK:?Set PS5_PAYLOAD_SDK to the ps5-payload-sdk checkout}"
out=${1:-nero-appctl.elf}
"$PS5_PAYLOAD_SDK/bin/prospero-clang" -O2 -Wall -Wextra -Werror \
  -o "$out" adapters/ps5/appctl.c
ls -l "$out"
