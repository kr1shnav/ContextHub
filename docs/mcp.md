# Context Hub with MCP coding clients

Context Hub includes a local MCP server that communicates over standard input and
output. Install `ctx` as described in the [README](../README.md#installation), then
create the index in the repository you want to explore:

```bash
ctx init .
ctx index .
```

Your MCP client starts the server with this command, from the root of that repository:

```bash
ctx mcp serve
```

From a Context Hub development checkout, use `uv run ctx mcp serve` instead.

`search_context`, `inspect_file` and `get_dependencies` always run locally.

`build_context_packet` uses NVIDIA by default. Set `NVIDIA_API_KEY` in the environment
that starts your MCP client; some clients pass only the variables listed in their own
server settings. To run it without a key or a network request, call it with
`"local_only": true`. If the key is missing, the tool returns an error that says so.
See the [provider guide](providers.md) for what is sent.

## Security boundaries

The server resolves every requested file against the configured repository
root. Absolute paths, `..` traversal, and symlinks that resolve outside the
repository are rejected. Sensitive paths such as `.env*`, credential/secret
files, and private-key containers (`.key`, `.pem`, `.p12`) are not exposed;
ordinary source names such as `secrets_manager.py` remain inspectable. Packet
content also redacts common API-key, token, password, secret, and bearer-value
assignments before returning them.

Tool failures return safe actionable messages. Diagnostics are written through
the local Python logger using only the tool name and exception type; secrets
and environment dumps are not logged by the MCP adapter.

## VS Code MCP configuration

VS Code documents workspace `.vscode/mcp.json` with a top-level `servers`
object. Its stdio entries support `type`, `command`, `args`, and `cwd`.
Create `.vscode/mcp.json` in the repository, keeping the working directory
explicit:

```json
{
  "servers": {
    "contextHub": {
      "type": "stdio",
      "command": "ctx",
      "args": ["mcp", "serve"],
      "cwd": "${workspaceFolder}"
    }
  }
}
```

The `${workspaceFolder}` value is a VS Code variable. This example has not been runtime-tested against a VS Code installation;
it follows the documented VS Code stdio schema.

## Claude Code project configuration

Claude Code documents project-scoped `.mcp.json` with a top-level `mcpServers`
object. From the repository root, add the server with:

```bash
claude mcp add --scope project contextHub -- ctx mcp serve
```

The resulting shape is:

```json
{
  "mcpServers": {
    "contextHub": {
      "command": "ctx",
      "args": ["mcp", "serve"]
    }
  }
}
```

Launch Claude Code from the repository root so the server inherits that
working directory. If the client supports an explicit working-directory field,
use the client’s documented field; do not copy VS Code’s `servers`/`cwd`
schema into Claude Code’s portable `.mcp.json` format. This configuration has
not been runtime-tested against Claude Code here.

Official references: [VS Code MCP configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration),
[VS Code MCP setup](https://code.visualstudio.com/docs/agent-customization/mcp-servers),
and [Claude Code MCP configuration](https://docs.anthropic.com/en/docs/claude-code/mcp).

## Agent workflow

Once the client connects, ask the agent to confirm the server and discover its
tools. A practical repository workflow is:

1. Call `search_context` with a focused query and a small `limit`, such as
   `{"query":"provider configuration","limit":10}`.
2. Call `inspect_file` on a promising repository-relative path from the search
   results, such as `src/context_hub/providers/config.py`.
3. Call `get_dependencies` for that file, or pass a dotted module name such
   as `context_hub.providers.config`.
4. Call `build_context_packet` with the actual coding task and conservative
   budgets, such as
   `{"task":"add provider configuration tests","max_files":5,"max_tokens":3000}`.
   Add `"local_only":true` to skip NVIDIA.
5. Use the returned selected paths, symbols, evidence, and statistics to plan
   the change. The packet is bounded by the requested file/token budgets and
   is assembled by Context Hub’s existing orchestrator.

Tool behavior is read-only from the MCP client’s perspective. File paths are
repository-relative, and the server does not return API keys or unrelated
files. `search_context` and `build_context_packet` require `ctx index`;
the inspection and dependency tools scan the repository directly.

## Troubleshooting

- If `build_context_packet` reports a missing API key, set `NVIDIA_API_KEY` for the
  server and restart it, or pass `"local_only": true`.
- If the server will not start, check that `ctx --help` works, then run `ctx mcp serve`
  from the target repository.
- If search or packet building reports an unavailable index, run `ctx init .`
  followed by `ctx index .` in that repository.
- If a client reports no tools, restart or refresh its MCP connection and
  inspect the client’s server output/log view. Client-specific runtime
  behavior has not been tested by this project.
