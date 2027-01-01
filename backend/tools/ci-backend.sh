#!/usr/bin/env bash
# Use a clean Git checkout with Python 3.12 and requirements-ci.txt installed.
# Only unit and smoke also work in a clean git archive (without .git).
set -euo pipefail
umask 077
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
mode=${1:-all}
case "$mode" in
  all|unit|postgres|smoke) ;;
  *) echo "Usage: bash backend/tools/ci-backend.sh [all|unit|postgres|smoke]" >&2; exit 2 ;;
esac
for private in ../.env .env .tmp-login.json; do
  if [[ -e "$private" || -L "$private" ]]; then
    echo "Refusing local configuration. Use a clean Git checkout." >&2
    exit 1
  fi
done

# Keep Unix socket paths short. Do not inherit user settings, service credentials,
# PG* connection options, external model paths, or developer PYTHONPATH.
scratch=$(mktemp -d /tmp/backend-ci.XXXXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
ocr=$(command -v tesseract)
clean=(env -i PATH="$PATH" HOME="$scratch" TMPDIR="$scratch" XDG_RUNTIME_DIR="$scratch" LANG=C.UTF-8
       PYTHONPATH="$PWD" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
       PDF_TEST_OCR_BIN="$(dirname -- "$ocr")" OMP_THREAD_LIMIT=1
       DATABASE_URL="postgresql+psycopg://postgres@/postgres?host=$scratch/no-server")
py() { "${clean[@]}" python -B "$@"; }

if [[ "$mode" == all || "$mode" == postgres ]]; then
  # check_rehearsal_postgres.py records the real build ID via git rev-parse.
  if [[ ! -e ../.git ]] || ! "${clean[@]}" git rev-parse --verify --quiet HEAD >/dev/null; then
    echo "A Git checkout with HEAD is required for $mode; an archive supports only unit or smoke." >&2
    exit 2
  fi
fi

# Fail rather than silently skipping the OCR, HTTP or editor bridge checks.
langs=$("${clean[@]}" tesseract --list-langs)
grep -qx rus <<< "$langs"
grep -qx eng <<< "$langs"
test -f ../frontend/app/src/lib/receiptLabels.js
"${clean[@]}" node --version
py - <<'PY'
from pathlib import Path
import subprocess
import sys

if sys.version_info[:2] != (3, 12) or not __debug__:
    raise SystemExit("Python 3.12 with assertions enabled is required")
from fastapi.testclient import TestClient
from PIL import ImageFont
import pgserver
import pypdfium2
import numpy

for font in ("DejaVuSans.ttf", "DejaVuSansMono.ttf"):
    ImageFont.truetype(font, 20)
bindir = Path(pgserver.__file__).parent / "pginstall/bin"
for binary in ("postgres", "pg_dump", "pg_restore"):
    subprocess.run([bindir / binary, "--version"], check=True)
PY

if [[ "$mode" == unit || "$mode" == all ]]; then
  py -m unittest discover -s tests -p 'test_*.py' -v
  py tools/score_receipt_rows.py --strict
  py tools/check_receipt_amounts.py --require-discounts
fi

# Only reviewed entry points. Each owns the creation and cleanup of its pgserver
# cluster and must run as __main__ in a fresh interpreter, not unittest discovery.
if [[ "$mode" != unit ]]; then
  suites=(registration_postgres bootstrap_owner_postgres receipt_photo_postgres pantry_import_postgres receipt_migration_postgres
          receipt_channels_postgres receipt_race_postgres
          pilot_backup_postgres household_isolation)
  if [[ "$mode" != smoke ]]; then
    suites+=(family_postgres checkout_postgres planning_postgres
             list_sync_postgres week_postgres insights_postgres two_cycles_postgres
             food_log_postgres food_undo_postgres meal_progress_postgres repeat_meals_postgres
             admin_accounts_postgres admin_analytics_postgres admin_dishes_postgres
             admin_health_postgres admin_overview_postgres admin_pilot_postgres admin_products_postgres
             admin_roles_postgres feedback_postgres support_queue_postgres
             pilot_postgres pilot_consent_postgres pilot_receipts_postgres rehearsal_postgres push_postgres
             scheduler_postgres)
  fi
  for suite in "${suites[@]}"; do
    echo "Running check_${suite}.py"
    py "tests/check_${suite}.py"
  done
  echo "Passed ${#suites[@]} disposable PostgreSQL suites."
fi
