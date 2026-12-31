# Optional NVIDIA provider

Context Hub works locally and does not need a provider. NVIDIA is the only hosted
provider, and it is off by default.

## What uses it

| Command | Uses NVIDIA | Sent to NVIDIA |
|---|---|---|
| `ctx agent-plan`, `ctx agent propose` | Always; they stop with instructions if it is not configured | The task and the contents of selected files |
| `ctx pack --hosted`, `ctx analyze --hosted` | Only with `--hosted` | The task, file paths, symbol names and scores |
| Everything else, including MCP | Never | Nothing |

## Turn it on

Both variables are required. A key alone does not enable the provider.

PowerShell:

```powershell
$env:CONTEXT_HUB_PROVIDER = "nvidia"
$env:NVIDIA_API_KEY = "<your key>"
ctx provider status
```

Linux and macOS:

```bash
export CONTEXT_HUB_PROVIDER=nvidia
export NVIDIA_API_KEY="<your key>"
ctx provider status
```

`ctx provider status` makes no network request and never shows the key. To turn the
provider off, unset `CONTEXT_HUB_PROVIDER`. Never store keys in the repository.

## Settings

These apply only when the provider is on.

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
| `This command needs a hosted model` | `CONTEXT_HUB_PROVIDER` is not set. |
| `NVIDIA API key is not configured` | `NVIDIA_API_KEY` is not set. |
| `Unsupported provider` | `CONTEXT_HUB_PROVIDER` is not `nvidia`. |
| HTTP 401 or 403 | The key was rejected, or your account cannot use the model. |
| HTTP 404 | The model ID or address is wrong, or the model is not enabled for your account. |
| HTTP 429 | You reached a rate limit or quota. |

Context Hub never switches to another provider or model by itself.
