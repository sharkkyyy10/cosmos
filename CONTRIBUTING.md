# Contributing

1. Install the toolchain once: `bash scripts/setup.sh` (Python ≥ 3.11, .NET SDK ≥ 10, Node ≥ 22; Rust stable once `Cargo.toml` exists).
2. Activate the hooks: `git config core.hooksPath scripts/hooks`.
3. Before every commit run the single quality gate: `bash scripts/check.sh`.

The Python package in `src/cosmos/` is the reference implementation. Any port of a computation (Rust, .NET,
TypeScript) must match it on the committed fixtures in `tests/fixtures/`.

Commits follow Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, ...), one logical change each.
