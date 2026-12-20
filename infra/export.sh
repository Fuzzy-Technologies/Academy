#!/usr/bin/env bash
# Schedule only on an approved backup runner. It holds the age public key only.
set -euo pipefail
umask 077
: "${ACADEMY_RECIPIENT:?Set the off-account age public recipient}"
: "${ACADEMY_DESTINATION:?Set a separate backup remote or a local test directory}"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
file="orders-$(date -u +%Y%m%dT%H%M%SZ).json.age"
python -m academy.maintenance "$@" export |
  age --encrypt --recipient "$ACADEMY_RECIPIENT" --output "$work/$file"
rclone copyto --immutable "$work/$file" "${ACADEMY_DESTINATION%/}/$file"
