# Changelog

All notable user-visible changes are recorded here. This project follows
semantic versioning for published releases. The current package version is
`0.1.0`; release publication is not performed by this repository workflow.

## Unreleased

### Breaking changes

- Removed Nebius. `CONTEXT_HUB_PROVIDER=nebius` and `NEBIUS_*` variables no longer work.
- `ctx pack` and `ctx analyze` are local by default. Add `--hosted` to use NVIDIA.
- MCP packets and `ctx agent validate` never use a hosted provider.
- `ctx scan`, `ctx index` and `ctx graph` reject folders that do not exist.
- `ctx agent propose --max-files` accepts at most 20, the existing proposal limit.

### Changed

- NVIDIA is used only when `CONTEXT_HUB_PROVIDER=nvidia` is set.
- `uv sync` installs pytest and Ruff. Removed the unused `tree-sitter` dependency.
- Rewrote the README, which now contains the complete CLI reference.

### Fixed

- `scan`, `deps` and `dependents` no longer crash on Windows when output is redirected.
- `--json` output is always valid JSON, and paths such as `[id].tsx` print correctly.
- `ctx search --path` filters before applying `--limit`.
- `ctx dependents` no longer lists the repository folder.
- The agent `build_context_packet` tool no longer rejects its token budget.

### Added earlier

- Added a reproducible offline demo repository and walkthrough.
- Added security boundary checks for repository symlinks, sensitive files,
  provider URLs, and secret-shaped diagnostic output.
- Added documentation and CI quality gates for the implemented CLI,
  evaluation, MCP, and agent workflows.

## 0.1.0

- Initial installable Context Hub package with the `ctx` console command.
