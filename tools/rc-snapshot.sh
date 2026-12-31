#!/usr/bin/env bash
# Inspect committed files, not a developer's config, working tree or index.
set -euo pipefail
umask 077
cd "$(git rev-parse --show-toplevel)"
revision=$(git rev-parse --verify 'HEAD^{commit}')
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
git ls-tree -r -z --name-only "$revision" > "$work/paths"
while IFS= read -r -d '' path; do
  case "/$path" in
    */.env.example) continue ;;
    */.env|*/.env.*|*/.tmp-login.json|*/.venv/*|*/.model-cache/*|*/node_modules/*|*/receipts/raw/*|/private/*|/backups/*|*.pfx|*.p12|*.key|*.dump|*.sqlite|*.sqlite3|*.db|*.onnx|*.safetensors|*.pt|*.pth|*.pkl)
      echo "Local-only path tracked in snapshot; inspect git ls-tree locally." >&2
      exit 1 ;;
  esac
done < "$work/paths"
mkdir "$work/tree"
git archive "$revision" | tar -xf - -C "$work/tree"
cd "$work/tree"
test -s .env.example
test -s backend/.env.example
gitleaks dir --no-banner --no-color --ignore-gitleaks-allow --redact=100 \
  --config tools/rc-gitleaks.toml --gitleaks-ignore-path "$work" .
echo "Snapshot checked: $revision"
