#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ ! -x "${SCRIPT_DIR}/bin/antigravity" ]]; then
  bash "${SCRIPT_DIR}/download_acp.sh"
fi

python3 "${SCRIPT_DIR}/demo_gateway.py"
python3 "${SCRIPT_DIR}/demo_wif.py"
python3 "${SCRIPT_DIR}/demo_steer_and_fork.py"
echo ""
echo "=== ALL AUTOMATED DEMOS PASSED ==="
