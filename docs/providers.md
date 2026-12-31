# NVIDIA provider

NVIDIA is the default and only AI provider. AI-powered commands use it as soon as
`NVIDIA_API_KEY` is set; there is no provider to select.

## What uses it

| Feature | Without NVIDIA | Sent to NVIDIA |
|---|---|---|
| `ctx pack`, `ctx analyze` | Add `--no-llm` | The task, file paths, symbol names and scores |
| MCP `build_context_packet` | Set `local_only` to `true` | The task, file paths, symbol names and scores |
| `ctx agent-plan`, `ctx agent propose` | Not available | The task and the contents of selected files |
| Everything else, including `ctx agent validate` and `ctx eval` | Always local | Nothing |

## Set the key

Create a key at [build.nvidia.com](https://build.nvidia.com/), then set it.

PowerShell:

```powershell
$env:NVIDIA_API_KEY = "your_api_key"
ctx provider status
```

Linux and macOS:

```bash
export NVIDIA_API_KEY=your_api_key
ctx provider status
```

`ctx provider status` makes no network request and never shows the key. Never store keys
in the repository.

## Settings

All of these are optional.

| Variable | Default | Purpose |
|---|---|---|
| `NVIDIA_MODEL` | `nvidia/nemotron-3.5-super-vl-120b-a12b` | Model ID, exactly as NVIDIA lists it |
| `NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1` | API address |
| `NVIDIA_REASONING_EFFORT` | `none` | `none`, `low` or `high` |
| `CONTEXT_HUB_TIMEOUT` | `60` | Seconds to wait for a response |
| `CONTEXT_HUB_RETRIES` | `2` | Retries after temporary failures, 0 to 5 |
| `CONTEXT_HUB_TEMPERATURE` | `0` | Output randomness, 0 to 2 |
| `CONTEXT_HUB_MAX_TOKENS` | `800` | Maximum length of the answer |
| `CONTEXT_HUB_MAX_CONTEXT_CHARS` | `12000` | Maximum characters of context sent |

Plans and patches are longer than an analysis. If an answer is cut off, raise
`CONTEXT_HUB_MAX_TOKENS`, especially with `low` or `high` reasoning.

## Errors

| Error | Meaning |
|---|---|
| `NVIDIA API key is not configured` | `NVIDIA_API_KEY` is not set. |
| `Unsupported provider` | An old `CONTEXT_HUB_PROVIDER` variable names another provider. Remove it; it is no longer needed. |
| HTTP 401 or 403 | The key was rejected, or your account cannot use the model. |
| HTTP 404 | The model ID or address is wrong, or the model is not enabled for your account. |
| HTTP 429 | You reached a rate limit or quota. |

After an error the command stops. Context Hub never switches to another provider, to
another model or to local mode by itself.
