# Contributing

Context Hub needs Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

## Set up

```bash
git clone https://github.com/kr1shnav/ContextHub.git
cd ContextHub
uv sync
uv run ctx --help
```

`uv sync` installs the locked dependencies, including pytest and Ruff.

## Check a change

```bash
uv run pytest
uv run ruff check .
uv run ruff format .
uv build
```

The project has no type checker. CI runs the same checks and a dependency audit on
pull requests to `master`; see [ci.md](ci.md).

## Guidelines

- Create a branch and keep each commit to one change, with a
  [Conventional Commits](https://www.conventionalcommits.org/) message.
- Add tests for behavior changes. Tests must not need a network connection or an API key.
- Commands that do not need a model must work without an API key. Do not add a fallback
  to another provider.
- Keep repository access read-only and inside the repository root.
- When you add or change a command, update the CLI reference in the README. A test
  checks that every command and option is documented there.
- Never commit API keys.
