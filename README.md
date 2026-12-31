# Context Hub

Context Hub is a command-line tool that finds the parts of a code repository that
matter for a task and packages them for an AI coding tool.

It scans your files, records symbols and imports in a small local database, and
builds a **context packet**: the relevant files for a task, kept within a size limit
you choose. Scanning, indexing and searching run on your machine. AI-powered commands use
NVIDIA and need an [API key](#configuration); without one, you can still build packets
locally with `--no-llm`.

It is for developers who use AI coding tools, and for anyone finding their way
around an unfamiliar codebase.

## Contents

- [Why Context Hub?](#why-context-hub)
- [Features](#features)
- [Installation](#installation)
- [Quick start](#quick-start)
- [CLI reference](#cli-reference)
- [Common workflows](#common-workflows)
- [Architecture](#architecture)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [License](#license)

## Why Context Hub?

AI coding tools work best when they see the right files and little else. Choosing
those files by hand is slow, and pasting a whole repository wastes the model's limit.

| | Text search | Context Hub |
|---|---|---|
| Matches | Text inside files | File paths, symbol names and imports |
| Follows imports | No | Yes, in both directions |
| Explains each result | No | Yes, with a score and a reason |
| Limits output size | No | Yes, by file count and estimated tokens |

Context Hub does not search inside function bodies or comments, so keep using text
search for that. Matching is based on words, not meaning.

## Features

- **Scanning:** detects languages and extracts symbols and imports. Python is parsed
  fully; JavaScript, TypeScript, Java, C, C++, Go and Rust use simpler patterns.
- **Local index:** stored in SQLite and updated only for files that changed.
- **Search:** ranked results with scores and reasons.
- **Dependencies:** what a file imports, and what imports it.
- **Context packets:** relevant file contents within a size limit, as text or JSON.
- **MCP server:** lets MCP-compatible coding tools query your repository. MCP (Model
  Context Protocol) is a standard way to connect tools to AI assistants.
- **Safe by default:** skips binary files, links that leave the repository, and files
  that look like secrets, such as `.env` and `.pem`.
- **AI-powered by NVIDIA:** refines file selection and writes plans and patch proposals.
  `--no-llm` keeps `pack` and `analyze` on your machine.

## Installation

You need [Git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/getting-started/installation/).
Context Hub needs Python 3.12 or newer; uv can download it for you.

**Windows (PowerShell), Linux and macOS** use the same commands:

```bash
git clone https://github.com/kr1shnav/ContextHub.git
cd ContextHub
uv tool install .
ctx --help
```

If `ctx` is not found, run `uv tool update-shell` and open a new terminal.

To update, run `git pull` and then `uv tool install --reinstall .` in the same folder.
To remove it, run `uv tool uninstall context-hub`.

To work on Context Hub itself, see [Development](#development).

## Quick start

Try it on the small example project included in this repository. `--no-llm` means you do
not need an API key yet:

```bash
cd examples/demo-repository
ctx init .
ctx index .
ctx search "task queue" --limit 2
ctx inspect queue.py
ctx pack "Explain how a task is submitted and processed" --no-llm
```

The last command prints:

```text
Context Packet
Task: Explain how a task is submitted and processed
Files: 3
Estimated tokens: 163
  app.py (0.75): Symbol match: processed, submitted
  queue.py (0.25): Symbol match: task
  worker.py (0.25): Symbol match: task
```

Token counts are estimates and may differ slightly on your machine. To get the file
contents as well, add `--json`. To let NVIDIA refine the selection, set
[`NVIDIA_API_KEY`](#configuration) and leave out `--no-llm`.

To use it on your own project, run `ctx init .` and `ctx index .` in that project's
folder. Context Hub keeps its data in `.context-hub/`; add that folder to your
`.gitignore`.

## CLI reference

Run commands from the root of the repository you want to explore. Add `--help` to any
command to see its options.

| Global option | Purpose |
|---|---|
| `--help` | Show help. |
| `--install-completion` | Install tab completion for your shell. |
| `--show-completion` | Print the completion script. |

Commands exit with `0` on success, `1` on failure and `2` for invalid arguments.

### Set up a project

#### `ctx version`

- **Purpose:** Print the installed version.
- **Syntax:** `ctx version`
- **Example:** `ctx version`
- **Expected result:** `Context Hub 0.1.0`

#### `ctx init`

- **Purpose:** Create the `.context-hub/` folder and its `project.json`.
- **Syntax:** `ctx init [PATH]`
- **Arguments:** `PATH` is the project folder. Default: the current folder.
- **Example:** `ctx init .`
- **Expected result:** The created folder, and whether Git was detected. Git is optional.

#### `ctx index`

- **Purpose:** Create or update the index used by `search`, `pack` and `analyze`.
- **Syntax:** `ctx index [PATH] [--force]`
- **Arguments:** `PATH` is the project folder. Default: the current folder.
- **Options:** `--force` re-reads every file, not only changed ones.
- **Example:** `ctx index .`
- **Expected result:** Counts of new, modified, deleted and unchanged files. Run it again
  after changing code.

#### `ctx status`

- **Purpose:** Show project details and when the index was last updated.
- **Syntax:** `ctx status [PATH]`
- **Arguments:** `PATH` is the project folder. Default: the current folder.
- **Example:** `ctx status`
- **Expected result:** A table of project details and index counts. It exits with `1` if
  the project has not been initialized.

### Explore code

These commands read files directly, so they do not need an index. The exception is
`ctx search`.

#### `ctx scan`

- **Purpose:** Summarize the languages, symbols and imports in a repository.
- **Syntax:** `ctx scan [PATH]`
- **Arguments:** `PATH` is the repository folder. Default: the current folder.
- **Example:** `ctx scan .`
- **Expected result:** File counts per language, and symbol and import totals. Nothing is saved.

#### `ctx inspect`

- **Purpose:** Show one file's language, size, symbols and imports.
- **Syntax:** `ctx inspect PATH`
- **Arguments:** `PATH` is a file path relative to the current folder.
- **Example:** `ctx inspect worker.py`
- **Expected result:** File details, then each symbol and import with its line number.

#### `ctx symbols`

- **Purpose:** List the classes, functions and methods in one file.
- **Syntax:** `ctx symbols PATH`
- **Arguments:** `PATH` is a file path relative to the current folder.
- **Example:** `ctx symbols queue.py`
- **Expected result:** One line per symbol, such as `method add (TaskQueue) lines 5-6`.

#### `ctx graph`

- **Purpose:** Summarize how files, symbols and imports are connected.
- **Syntax:** `ctx graph [PATH]`
- **Arguments:** `PATH` is the repository folder. Default: the current folder.
- **Example:** `ctx graph .`
- **Expected result:** Totals, including imports that could not be matched to a file in
  the repository.

#### `ctx deps`

- **Purpose:** Show what a file imports.
- **Syntax:** `ctx deps PATH`
- **Arguments:** `PATH` is a file path relative to the current folder.
- **Example:** `ctx deps worker.py`
- **Expected result:** `-> queue.py`. External packages are listed by name.

#### `ctx dependents`

- **Purpose:** Show which files import a file.
- **Syntax:** `ctx dependents PATH`
- **Arguments:** `PATH` is a file path relative to the current folder.
- **Example:** `ctx dependents queue.py`
- **Expected result:** `<- app.py` and `<- worker.py`.

#### `ctx search`

- **Purpose:** Find files and symbols by name. Requires an index.
- **Syntax:** `ctx search QUERY [OPTIONS]`
- **Arguments:** `QUERY` is one or more words, in quotes.

| Option | Purpose |
|---|---|
| `--limit N` | Maximum results, 1 to 100. Default: 20. |
| `--path PREFIX` | Only show paths that start with this text. |
| `--explain` | Show the signals behind each score. |

- **Example:** `ctx search "task queue" --limit 5`
- **Expected result:** Ranked paths and symbols, each with a score, a reason and an
  estimated size.

### Prepare context

#### `ctx pack`

- **Purpose:** Build a context packet for a task. Uses [NVIDIA](#configuration) to refine the
  selection, or runs locally with `--no-llm`. Requires an index.
- **Syntax:** `ctx pack TASK [OPTIONS]`
- **Arguments:** `TASK` describes what you want to do, in quotes.

| Option | Purpose |
|---|---|
| `--max-files N` | Maximum files, 1 to 100. Default: 10. |
| `--max-tokens N` | Maximum estimated tokens, at least 100. Default: 6000. |
| `--json` | Print the full packet, including file contents. |
| `--no-llm` | Run locally: no API key, no network request. |

- **Example:** `ctx pack "Explain task processing" --max-files 5 --no-llm --json`
- **Expected result:** The selected files with scores and reasons. With `--json`, the
  `assembled_context` field holds text you can give to an AI tool.

Packets contain your source code. Review them before sharing.

A file too large for the token limit is included as an excerpt of its matching classes
and functions, marked with line numbers. If a file you expect is missing, raise
`--max-tokens` or find it with `ctx search`.

#### `ctx analyze`

- **Purpose:** Describe a task: its type, likely files and symbols, and open questions. Uses
  [NVIDIA](#configuration), or lists index matches with `--no-llm`. Requires an index.
- **Syntax:** `ctx analyze TASK [OPTIONS]`
- **Arguments:** `TASK` describes what you want to do, in quotes.

| Option | Purpose |
|---|---|
| `--limit N` | Maximum index matches to consider, 1 to 50. Default: 10. |
| `--json` | Print JSON. |
| `--no-llm` | Run locally: no API key, no network request. |

- **Example:** `ctx analyze "explain the task queue" --no-llm`
- **Expected result:** Keywords, likely files, likely symbols and a confidence score. With
  `--no-llm`, fields that need a model, such as domains, stay empty.

#### `ctx mcp serve`

- **Purpose:** Start the MCP server for the current repository.
- **Syntax:** `ctx mcp serve`
- **Example:** `ctx mcp serve`
- **Expected result:** The process waits for an MCP client and prints nothing. You normally
  let your coding tool start it. See the [MCP guide](docs/mcp.md).

### Plan and review changes

`agent-plan` and `agent propose` need an [NVIDIA API key](#configuration) and have no local
mode. None of these commands changes your source files.

#### `ctx agent-plan`

- **Purpose:** Ask NVIDIA for a step-by-step plan.
- **Syntax:** `ctx agent-plan TASK [OPTIONS]`
- **Arguments:** `TASK` describes the change, in quotes.

| Option | Purpose |
|---|---|
| `--max-files N` | Maximum files to send, 1 to 100. Default: 10. |
| `--max-tokens N` | Maximum estimated tokens, 100 to 100000. Default: 6000. |
| `--json` | Print JSON. |

- **Example:** `ctx agent-plan "Add a retry to the task worker"`
- **Expected result:** A summary, an objective and numbered steps. Plans that mention files
  outside the packet are rejected.

#### `ctx agent propose`

- **Purpose:** Ask NVIDIA for a patch to review. The patch is never applied.
- **Syntax:** `ctx agent propose TASK [OPTIONS]`
- **Arguments:** `TASK` describes the change, in quotes.

| Option | Purpose |
|---|---|
| `--max-files N` | Maximum files, 1 to 20. Default: 10. |
| `--max-tokens N` | Maximum estimated tokens, 100 to 100000. Default: 6000. |
| `--output-dir PATH` | Save the patch in this folder inside the repository. |
| `--filename NAME` | Name of the saved patch. Default: `proposal.patch`. |
| `--json` | Print JSON. |

- **Example:** `ctx agent propose "Add a retry" --output-dir proposals`
- **Expected result:** A summary, the reasoning and the affected files. The patch is saved
  only if you set `--output-dir`.

#### `ctx agent validate`

- **Purpose:** Check that a saved patch is well formed and stays inside the repository.
  Works locally.
- **Syntax:** `ctx agent validate PROPOSAL_FILE [OPTIONS]`
- **Arguments:** `PROPOSAL_FILE` is a patch file inside the repository.

| Option | Purpose |
|---|---|
| `--check NAME` | Request a check: `pytest` or `py_compile`. Repeat for both. |
| `--path PATH` | The Python file for `py_compile`. |
| `--execute` | Run the requested checks. Without it, they are reported as `not_run`. |
| `--json` | Print JSON. |

- **Example:** `ctx agent validate proposals/proposal.patch`
- **Expected result:** `Validation: passed` or `Validation: failed`. Checks run against your
  current files, not the patched version.

#### `ctx provider status`

- **Purpose:** Show the NVIDIA settings. It makes no network request.
- **Syntax:** `ctx provider status`
- **Example:** `ctx provider status`
- **Expected result:** The model, the endpoint and whether a key is set. The key is never
  shown.

### Measure quality

These commands are for people developing Context Hub. Their test questions are about
Context Hub's own code, so run them in this repository, after `ctx index .`. See
the [evaluation guide](docs/evaluation.md).

These options are shared by the `eval` commands that list them:

| Option | Purpose |
|---|---|
| `--json` | Print the report as JSON. |
| `--output PATH` | Also save the report as JSON. |
| `--dataset PATH` | Use your own question file. |
| `--repository PATH` | Repository to evaluate. Default: the current folder. |
| `--max-files N` | Maximum files per packet. Default: 10. |
| `--max-tokens N` | Maximum estimated tokens per packet. Default: 6000. |
| `--max-characters N` | Maximum characters per packet. Default: 24000. |

#### `ctx benchmark-validate`

- **Purpose:** Check that the search test questions match the code.
- **Syntax:** `ctx benchmark-validate [--dataset PATH] [--repository PATH]`
- **Example:** `ctx benchmark-validate`
- **Expected result:** The number of questions, and whether every expected file and symbol exists.

#### `ctx eval retrieval`

- **Purpose:** Measure search accuracy.
- **Syntax:** `ctx eval retrieval [--k N] [--dataset PATH] [--json] [--output PATH]`
- **Options:** `--k` is how many top results to score. Repeat it for several values.
  Default: 1, 3 and 5.
- **Example:** `ctx eval retrieval --k 1 --k 5`
- **Expected result:** Precision, recall and ranking scores.

#### `ctx eval packets`

- **Purpose:** Measure how well packets include the expected files.
- **Syntax:** `ctx eval packets [--max-files N] [--max-tokens N] [--max-characters N] [--dataset PATH] [--json] [--output PATH]`
- **Example:** `ctx eval packets --max-files 5`
- **Expected result:** Coverage, token use and how often limits were respected.

#### `ctx eval performance`

- **Purpose:** Measure speed on temporary copies of a repository.
- **Syntax:** `ctx eval performance [--repeats N] [--warmups N] [--repository PATH] [--max-files N] [--max-tokens N] [--max-characters N] [--dataset PATH] [--json] [--output PATH]`
- **Options:** `--repeats` is the number of measured runs, default 3. `--warmups` is the
  number of unmeasured runs first, default 1.
- **Example:** `ctx eval performance --repeats 1 --warmups 0`
- **Expected result:** Timings for indexing, search and packets.

#### `ctx eval agent`

- **Purpose:** Score saved plans and patches. It does not run a model.
- **Syntax:** `ctx eval agent [--artifacts PATH] [--repository PATH] [--dataset PATH] [--json] [--output PATH]`
- **Options:** `--artifacts` is a JSON file of results, keyed by task ID.
- **Example:** `ctx eval agent`
- **Expected result:** Scores per task. Tasks without results are listed as not provided.

#### `ctx eval all`

- **Purpose:** Run several evaluations and optionally fail below a threshold.
- **Syntax:** `ctx eval all [OPTIONS]`

| Option | Purpose |
|---|---|
| `--suite NAME` | `retrieval`, `packets`, `performance` or `agent`. Repeat to select several. Default: all. |
| `--save-baseline PATH` | Save this report to compare with later. |
| `--baseline PATH` | Compare with a saved report. |
| `--min-retrieval-precision N` | Fail below this value, 0 to 1. |
| `--min-packet-coverage N` | Fail below this value, 0 to 1. |
| `--max-budget-violation-rate N` | Fail above this value, 0 to 1. |
| `--max-latency-regression N` | Fail above this slowdown; `0.10` means 10%. Needs `--baseline`. |

It also accepts `--k`, `--repeats`, `--warmups`, `--repository`, `--max-files`,
`--max-tokens`, `--json` and `--output`, described above.

- **Example:** `ctx eval all --suite retrieval --suite packets`
- **Expected result:** A combined report. It exits with `1` if a suite or threshold fails.

## Common workflows

**Start using Context Hub in a project**

```bash
ctx init .
ctx index .
ctx status
```

**Get to know an unfamiliar codebase**

```bash
ctx scan .
ctx graph .
ctx search "task" --limit 10
```

**Look closely at one file**

```bash
ctx inspect worker.py
ctx symbols worker.py
```

**Check what a change could affect**

```bash
ctx deps worker.py
ctx dependents queue.py
```

**Prepare context for an AI coding tool**

```bash
ctx index .
ctx analyze "explain the task queue"
ctx pack "explain the task queue" --max-files 5 --json > packet.json
```

Add `--no-llm` to `analyze` and `pack` to run them without an API key.

If your tool supports MCP, connect it once instead and let it ask for context itself.
For example, with Claude Code:

```bash
claude mcp add --scope project contextHub -- ctx mcp serve
```

## Architecture

```mermaid
flowchart TD
    CLI[CLI: cli.py] --> Scan
    CLI --> Retrieval
    CLI --> Packet
    MCP[MCP server: mcp_server.py] --> Retrieval
    MCP --> Packet
    Files[Repository files] --> Scan[Scan and parse]
    Scan --> Index[(SQLite index)]
    Scan --> Graph[Import graph, in memory]
    Index --> Retrieval[Retrieval]
    Retrieval --> Packet[Context packet]
    Graph --> Packet
    Packet --> Output[Text, JSON or MCP response]
    Packet <-. unless local only .-> NVIDIA[NVIDIA model]
```

| Module | Responsibility |
|---|---|
| `cli.py` | Commands and output. |
| `scanner.py`, `parsing.py`, `languages.py` | Find files; extract symbols and imports. |
| `storage/` | Create and update the SQLite index. |
| `graph.py` | Connect files, symbols and imports. |
| `retrieval/` | Rank index entries for a query. |
| `orchestration/` | Combine search and graph results into a packet within its limits. |
| `analysis.py` | Describe a task with NVIDIA, or from index matches. |
| `mcp_server.py` | Offer the same features to MCP clients. |
| `agent_harness.py`, `proposals.py`, `validation.py` | Plans, patch proposals and patch checks. |
| `providers/` | The NVIDIA connection. |
| `evaluation.py` and related files | Quality and speed measurements. |

`ctx index` scans the files and saves what it finds. `ctx pack` searches that index,
follows imports to add related files, then reads the best matches until it reaches your
limits. More detail is in the [architecture guide](docs/architecture.md).

## Configuration

AI-powered commands use NVIDIA. The only setting they need is an API key, which you can
create at [build.nvidia.com](https://build.nvidia.com/).

Windows (PowerShell):

```powershell
$env:NVIDIA_API_KEY = "your_api_key"
ctx provider status
```

Linux and macOS:

```bash
export NVIDIA_API_KEY=your_api_key
ctx provider status
```

These last until you close the terminal. Never save a key in your repository.

| Command | Without a key | Sent to NVIDIA |
|---|---|---|
| `pack`, `analyze` | Add `--no-llm` to run locally | Task, file paths, symbol names and scores |
| `agent-plan`, `agent propose` | Not available | Task and the contents of selected files |
| MCP `build_context_packet` | Use `local_only` | Task, file paths, symbol names and scores |
| Everything else | Works | Nothing |

If the key is missing or a request fails, the command stops with an error. Context Hub
never switches to another provider. The model and other optional settings are in the
[provider guide](docs/providers.md).

Index data stays in `.context-hub/`. Files matched by simple `.gitignore` entries, such as
`build/` or `notes.txt`, are skipped. Wildcard patterns such as `*.log` are not supported yet.

## Troubleshooting

| Problem | Solution |
|---|---|
| `ctx` is not found | Run `uv tool update-shell`, then open a new terminal. |
| `No Context Hub index found` | Run `ctx index .` in the root of the repository. |
| `File not found or ignored` | Use a path relative to the current folder. Ignored and secret-looking files are not available. |
| Search misses new code | Run `ctx index .` again. |
| Search finds nothing | Use words from file, class or function names. |
| `NVIDIA API key is not configured` | Set [`NVIDIA_API_KEY`](#configuration), or add `--no-llm` to `pack` or `analyze`. |
| `Unsupported provider` | Remove the `CONTEXT_HUB_PROVIDER` variable; it is no longer needed. |
| An import is not matched to a file | Absolute imports in projects with a `src/` folder are not matched yet. |

There is more in the [troubleshooting guide](docs/troubleshooting.md).

## Development

```bash
git clone https://github.com/kr1shnav/ContextHub.git
cd ContextHub
uv sync
uv run ctx --help
```

Before sending a change, run:

```bash
uv run pytest
uv run ruff check .
uv run ruff format .
```

To contribute, create a branch, keep each commit to one change, add tests, and open a
pull request against `master`. See the [contributing guide](docs/contributing.md).

## License

Context Hub is available under the [MIT License](LICENSE).
