#!/bin/bash
set -euo pipefail
HB_CHECKOUT="$(cd -- "$(dirname -- "$0")" && pwd -P)"
exec /bin/bash "$HB_CHECKOUT/tools/bootstrap.sh" "$@"
