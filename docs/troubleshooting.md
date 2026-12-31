# Troubleshooting

## Installation and tests

- If `uv sync` cannot resolve Python, install Python 3.12+ and ensure uv can
  discover it. `requires-python` is `>=3.12`.
- If pytest or Ruff is missing, run `uv sync`; it installs the development tools.
- If `uv` reports a locked-resolution or cache error, check `uv.lock`, network
  access to package indexes, and local cache permissions. Do not reuse a stale
  virtual environment from another machine.
- If `uv build` fails, inspect the Hatchling build error and confirm the build
  environment can obtain the build dependency.

## Indexing and retrieval

- `ctx search` and MCP `search_context` require `.context-hub/index.db`. Run
  `ctx init .` and `ctx index .` from the repository being inspected.
- Re-run `ctx index`; it is incremental. Use `ctx index --force` when a full
  reparse is intentionally required.
- `ctx inspect` and `ctx symbols` take repository-relative paths. Sensitive
  names and private-key suffixes are intentionally ignored.

## Packets and NVIDIA

- If a command reports that the NVIDIA API key is not configured, set `NVIDIA_API_KEY`
  as described in [providers.md](providers.md). `ctx pack` and `ctx analyze` also run
  without a key when you add `--no-llm`.
- If `ctx pack` or `ctx analyze` reports a missing index, run `ctx index .` first.
- Use `ctx provider status` to check the configuration without showing the key.

## MCP

- The implemented transport is stdio. Run `ctx mcp serve` from the
  repository root or configure the client’s working directory explicitly.
- If no tools appear, restart the client’s MCP connection and inspect its local
  server log. Client configuration schemas are client-specific; see `mcp.md`.
- MCP rejects traversal, absolute paths, symlink escapes, and sensitive files by
  design.
