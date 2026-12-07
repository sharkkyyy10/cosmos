#!/usr/bin/env bash
# The quality gate. Must pass before every commit and in CI.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
step() { printf '\n\033[1;35m== %s\033[0m\n' "$*"; }
step "scripts"
for f in scripts/*.sh scripts/hooks/*; do bash -n "$f"; done
node --check scripts/cf-assets.mjs && node --check worker/index.js
step "python"
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy src
.venv/bin/python -m pytest -q
if [[ -f Cargo.toml ]]; then
  step "rust"
  cargo fmt --all -- --check
  cargo clippy --workspace --all-targets -- -D warnings
  cargo test --workspace
  step "wasm"
  bash scripts/wasm.sh cosmos-wasm cosmos_wasm
fi
step "dotnet format"
dotnet format --verify-no-changes --no-restore
step "dotnet build (warnings are errors)"
dotnet build -c Release --no-restore -warnaserror
step "dotnet test (unit, Constellation end-to-end proof)"
dotnet test -c Release --no-build
step "dotnet pack"
dotnet pack -c Release --no-build -o "$TMP/packages"
ls "$TMP/packages"/*.nupkg >/dev/null
step "cross-language contracts (.NET writes, Python validates, and back)"
dotnet run --project dotnet/src/Cosmos.Tool -c Release --no-build -- visa --sample constellation --seed 7 --out "$TMP/visa"
dotnet run --project dotnet/src/Cosmos.Tool -c Release --no-build -- seismo --sample constellation --seed 7 --out "$TMP/seismo"
.venv/bin/cosmos schema check visa "$TMP"/visa/*.json
.venv/bin/cosmos schema check seismo "$TMP"/seismo/*.json
.venv/bin/cosmos place --synthetic --seed 7 --visas "$TMP/visa" --out "$TMP/placement.json"
dotnet run --project dotnet/src/Cosmos.Tool -c Release --no-build -- placement-check "$TMP/placement.json"
step "certificates replay deterministically"
.venv/bin/cosmos cert verify results/certificates --quick
step "benchmark (quick) + MBB schema"
.venv/bin/cosmos bench --quick --out "$TMP/mbb.json"
node scripts/validate_mbb.mjs "$TMP/mbb.json" --protocol cosmos
node scripts/validate_mbb.mjs results/mbb.json --protocol cosmos
cmp -s results/mbb.json site/public/data/mbb.json || { echo 'site/public/data/mbb.json must equal results/mbb.json' >&2; exit 1; }
step "site"
(cd site && npm run check)
step "deploy dry run"
bash scripts/deploy.sh --dry-run
printf '\n\033[1;32m✔ all checks passed\033[0m\n'
