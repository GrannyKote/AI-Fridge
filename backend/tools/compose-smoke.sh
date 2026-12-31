#!/usr/bin/env bash
# Run the committed snapshot, never the local .env, existing DB or production project.
set -euo pipefail
umask 077
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
mode=${1:-base}
case "$mode" in
  base) extra=() ;;
  all) extra=(docker-compose.ml.yaml docker-compose.whisper.yaml docker-compose.scheduler.yaml)
       : "${PD_ML_MODEL_PATH:?Specify an absolute ONNX model path}"
       : "${WHISPER_MODEL_DIR:?Specify an absolute path to local Whisper weights}"
       [[ $PD_ML_MODEL_PATH = /* && -f $PD_ML_MODEL_PATH && $WHISPER_MODEL_DIR = /* && -d $WHISPER_MODEL_DIR ]] ;;
  *) echo "Usage: $0 [base|all]" >&2; exit 2 ;;
esac
work=$(mktemp -d /tmp/pd-compose-XXXXXXXX)
project=pd98-$(openssl rand -hex 8)
export POSTGRES_PASSWORD=$(openssl rand -hex 24)
export JWT_SECRET=$(openssl rand -hex 32)
export POSTGRES_BIND_ADDR=127.0.0.1 DOMAIN=:80
unset COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME COMPOSE_ENV_FILES
files=(-f docker-compose.yml)
for file in "${extra[@]}"; do files+=(-f "$file"); done
files+=(-f backend/tools/compose-smoke.yaml)
compose() { (cd "$work" && docker compose --env-file /dev/null -p "$project" "${files[@]}" "$@"); }
cleanup() {
  if [[ ${started:-} == yes ]]; then
    compose down -v --timeout 25 || echo "Check removal of temporary project $project" >&2
  fi
  [[ $work == /tmp/pd-compose-???????? ]] && rm -rf -- "$work"
}
trap cleanup EXIT
git archive HEAD backend frontend/app frontend/Dockerfile frontend/.dockerignore frontend/nginx.conf \
    caddy/Caddyfile docker-compose.yml "${extra[@]}" |
    (umask 022; tar -x -C "$work" --exclude='.env*' --exclude='.tmp-login.json')
echo "Isolated project $project, revision $(git rev-parse --short HEAD), mode $mode"
compose config --quiet
compose build
started=yes
compose up -d --no-build --wait --wait-timeout 215
compose ps --format '{{.Service}} {{.State}} {{.Health}}'
endpoint=$(compose port caddy 80)
[[ $endpoint =~ ^127\.0\.0\.1:[0-9]+$ ]]
revision=$(compose exec -T postgres psql -U postgres -d diplom -Atc 'select version_num from diplom_all.alembic_version')
echo "Revision $revision"
[[ $revision == 0054 ]]
if [[ $mode == all ]]; then
  compose exec -T scheduler python -B -m app.scheduler --once
  compose exec -T backend python -B -c 'from app.services.appearance import _exchange
assert _exchange(bytes(range(256)) * 588) == {"name": None}
print("OK: backend -> ML -> no confident food for synthetic stripes")'
fi
(cd "$work" && python3 -B backend/tools/check_compose.py "$endpoint" "$mode")
