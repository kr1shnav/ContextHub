# Changelog

All notable user-visible changes are recorded here. This project follows
semantic versioning for published releases. The current package version is
`0.1.0`; release publication is not performed by this repository workflow.

## Unreleased

### Breaking changes

- Removed Nebius. `CONTEXT_HUB_PROVIDER=nebius` and `NEBIUS_*` variables no longer work.
- NVIDIA is the default and only AI provider, and needs only `NVIDIA_API_KEY`.
  `CONTEXT_HUB_PROVIDER` is no longer needed.
- `ctx pack`, `ctx analyze` and the MCP `build_context_packet` tool need the key unless you
  pass `--no-llm` or `local_only`.
- `ctx agent validate` never uses a model.
- `ctx scan`, `ctx index` and `ctx graph` reject folders that do not exist.
- `ctx agent propose --max-files` accepts at most 20, the existing proposal limit.

### Changed

- Context packets rank whole files by how well they match the task. Files linked by imports
  rank below the match that led to them.
- Files too large for a packet are included as excerpts of their matching symbols.
- Scanning and graph building are faster on large repositories.
- `uv sync` installs pytest and Ruff. Removed the unused `tree-sitter` dependency.
- Rewrote the README, which now contains the complete CLI reference.

### Fixed

- `scan`, `deps` and `dependents` no longer crash on Windows when output is redirected.
- `--json` output is always valid JSON, and paths such as `[id].tsx` print correctly.
- `ctx search --path` filters before applying `--limit`.
- `ctx dependents` no longer lists the repository folder.
- `--max-tokens` values above 6000 are honored.
- `ctx pack` reports a failed NVIDIA request instead of continuing without it.
- The agent `build_context_packet` tool no longer rejects its token budget.

### Added earlier

- Added a reproducible offline demo repository and walkthrough.
- Added security boundary checks for repository symlinks, sensitive files,
  provider URLs, and secret-shaped diagnostic output.
- Added documentation and CI quality gates for the implemented CLI,
  evaluation, MCP, and agent workflows.

## 0.1.0

- Initial installable Context Hub package with the `ctx` console command.
