"""Command-line interface for Context Hub foundation commands."""

import io
import json
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from .agent_evaluation import AgentTaskDataset, evaluate_agent_dataset, render_agent_summary
from .agent_harness import AgentHarness, AgentTask
from .analysis import analyze_locally, analyze_task
from .benchmark import load_dataset, summarize, verify_expected_evidence
from .evaluation import evaluate_dataset, index_metadata, render_summary
from .graph import build_code_graph
from .mcp_server import serve_stdio
from .orchestration import ContextBudget, ContextOrchestrator
from .packet_evaluation import evaluate_packets, render_packet_summary
from .performance import render_performance_summary, run_performance_benchmark, validate_repeats
from .project import init_project, project_status
from .proposals import ChangeProposal, ProposalGenerator, ProposalLimits, ProposedFileDiff
from .providers import MockProvider, ProviderError, get_provider
from .providers.config import ProviderSettings
from .retrieval import RetrievalEngine, RetrievalQuery
from .scanner import scan_repository
from .storage import IndexDatabase, index_repository
from .unified_evaluation import SUITES, render_unified_summary, run_unified_evaluation
from .validation import CheckKind, ProposalValidator, ValidationCheck, ValidationRequest

app = typer.Typer(name="ctx", help="Context orchestration infrastructure for coding agents.")
provider_app = typer.Typer(name="provider", help="Optional hosted-provider configuration.")
mcp_app = typer.Typer(name="mcp", help="Model Context Protocol server commands.")
agent_app = typer.Typer(name="agent", help="Read-only agent planning and proposal commands.")
eval_app = typer.Typer(name="eval", help="Deterministic benchmark evaluation commands.")
app.add_typer(provider_app)
app.add_typer(mcp_app)
app.add_typer(agent_app)
app.add_typer(eval_app)
console = Console()
HOSTED_HELP = "Send the task and matching repository context to the configured hosted model."


def _print(text: str, style: str | None = None) -> None:
    """Print text exactly as given: no markup parsing and no wrapping at the console width."""
    console.print(text, style=style, markup=False, highlight=False, soft_wrap=True)


def _print_json(text: str) -> None:
    """Print ASCII-only JSON so it stays valid whatever the output encoding."""
    typer.echo(json.dumps(json.loads(text), indent=2))


@app.callback()
def _configure_output() -> None:
    # Redirected output on Windows may use a legacy code page. Replace characters
    # it cannot represent rather than crashing.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")


def _require_index() -> Path:
    """Return the current repository's index path, or exit with instructions."""
    database_path = Path.cwd() / ".context-hub" / "index.db"
    if not database_path.is_file():
        _print("No Context Hub index found. Run `ctx index` first.")
        raise typer.Exit(code=1)
    return database_path


@mcp_app.command("serve")
def mcp_serve() -> None:
    """Start the Context Hub MCP server over stdio."""
    try:
        serve_stdio()
    except Exception as exc:
        typer.echo(f"Context Hub MCP server failed to start: {exc}", err=True)
        raise typer.Exit(code=1) from exc


@app.command()
def version() -> None:
    """Print the Context Hub version."""
    _print(f"Context Hub {__version__}")


@app.command()
def init(path: Annotated[Path, typer.Argument(help="Project directory.")] = Path(".")) -> None:
    """Initialize Context Hub metadata for a project."""
    directory, has_git = init_project(path)
    _print(f"Initialized {directory}")
    if has_git:
        _print("Git repository detected.")
    else:
        _print("No Git repository detected. Initialize Git when ready.", style="yellow")


@app.command()
def status(path: Annotated[Path, typer.Argument(help="Project directory.")] = Path(".")) -> None:
    """Show Context Hub project status."""
    data = project_status(path.resolve())
    if data is None:
        _print("Context Hub is not initialized. Run `ctx init`.")
        raise typer.Exit(code=1)
    table = Table(title="Context Hub status")
    table.add_column("Property", style="cyan")
    table.add_column("Value", overflow="fold")
    for key in ("project_root", "git_root", "context_hub_version", "initialized_at"):
        table.add_row(key, str(data.get(key) or "not detected"))
    console.print(table)
    index = IndexDatabase(path.resolve() / ".context-hub" / "index.db")
    try:
        index.open()
        index_data = index.status(path.resolve())
    finally:
        index.close()
    if index_data:
        _print(
            f"Index: initialized | Files: {index_data['files']} | Symbols: {index_data['symbols']} | Imports: {index_data['imports']}"
        )
        _print(f"Last indexed: {index_data['last_indexed'] or 'never'}")
    else:
        _print("Index: not initialized")


@app.command()
def index(
    path: Annotated[
        Path, typer.Argument(help="Project directory.", exists=True, file_okay=False)
    ] = Path("."),
    force: Annotated[bool, typer.Option("--force", help="Reparse all discovered files.")] = False,
) -> None:
    """Create or incrementally update the local SQLite repository index."""
    result = index_repository(path, force=force)
    _print("Context Hub Index")
    for label in ("scanned", "new", "modified", "deleted", "unchanged", "parsed"):
        _print(f"{label.title()}: {getattr(result, label)}")
    _print("Index updated successfully.", style="green")


@app.command()
def scan(
    path: Annotated[
        Path, typer.Argument(help="Repository directory.", exists=True, file_okay=False)
    ] = Path("."),
) -> None:
    """Scan repository files and report deterministic intelligence."""
    repository = scan_repository(path)
    parsed = [f for f in repository.files if f.parsed is not None]
    symbols = sum(len(f.parsed.symbols) for f in parsed)
    imports = sum(len(f.parsed.imports) for f in parsed)
    _print(f"Files: {len(repository.files)}")
    for language, count in sorted(
        {
            f.language: sum(x.language == f.language for x in repository.files)
            for f in repository.files
        }.items()
    ):
        _print(f"  {language}: {count}")
    _print(f"Source files parsed: {len(parsed)}")
    _print(f"Symbols discovered: {symbols}")
    _print(f"Imports discovered: {imports}")
    _print("Repository scan complete", style="green")


def _file_or_exit(root: Path, relative: Path):
    repository = scan_repository(root)
    target = relative.as_posix()
    for item in repository.files:
        if item.path == target:
            return item
    _print(f"File not found or ignored: {target}")
    raise typer.Exit(code=1)


@app.command()
def inspect(path: Annotated[Path, typer.Argument(help="Repository-relative file path.")]) -> None:
    """Inspect one repository file."""
    item = _file_or_exit(Path.cwd(), path)
    _print(item.path)
    _print(f"Language: {item.language}\nLines: {item.lines}\nSize: {item.size} bytes")
    if item.parsed:
        _print(f"Symbols: {len(item.parsed.symbols)}\nImports: {len(item.parsed.imports)}")
        for symbol in item.parsed.symbols:
            _print(f"  {symbol.kind.value} {symbol.name} (line {symbol.start_line})")
        for imported in item.parsed.imports:
            _print(f"  import {imported.name} (line {imported.line})")
    if item.parsed and item.parsed.parse_error:
        _print(f"Parse warning: {item.parsed.parse_error}")


@app.command()
def symbols(path: Annotated[Path, typer.Argument(help="Repository-relative file path.")]) -> None:
    """List symbols discovered in one file."""
    item = _file_or_exit(Path.cwd(), path)
    if not item.parsed:
        _print("No parser available for this language.")
        return
    for symbol in item.parsed.symbols:
        parent = f" ({symbol.parent})" if symbol.parent else ""
        _print(
            f"{symbol.kind.value:<10} {symbol.name}{parent}  lines {symbol.start_line}-{symbol.end_line}"
        )


@app.command("graph")
def graph_command(
    path: Annotated[
        Path, typer.Argument(help="Repository directory.", exists=True, file_okay=False)
    ] = Path("."),
) -> None:
    """Build and summarize the repository code graph."""
    repository = scan_repository(path)
    graph = build_code_graph(repository)
    counts: dict[str, int] = {}
    for edge in graph.edges:
        counts[edge.kind] = counts.get(edge.kind, 0) + 1
    _print("Context Hub Code Graph")
    for key, value in graph.stats().items():
        _print(f"{key.replace('_', ' ').title()}: {value}")


def _graph_for_current_repo() -> tuple[object, Path]:
    root = Path.cwd()
    return build_code_graph(scan_repository(root)), root


@app.command()
def deps(path: Annotated[Path, typer.Argument(help="Repository-relative file path.")]) -> None:
    """Show direct dependencies of a file."""
    graph, _ = _graph_for_current_repo()
    node = f"file:{path.as_posix()}"
    if graph.get_node(node) is None:
        _print(f"File not found or ignored: {path}")
        raise typer.Exit(code=1)
    _print(f"Dependencies for {path}")
    for target in sorted(graph.get_dependencies(node)):
        item = graph.get_node(target)
        _print(f"  -> {item.path if item and item.path else item.name if item else target}")


@app.command()
def dependents(
    path: Annotated[Path, typer.Argument(help="Repository-relative file path.")],
) -> None:
    """Show files that depend on a file."""
    graph, _ = _graph_for_current_repo()
    node = f"file:{path.as_posix()}"
    if graph.get_node(node) is None:
        _print(f"File not found or ignored: {path}")
        raise typer.Exit(code=1)
    _print(f"Dependents of {path}")
    for source in sorted(graph.dependents(node)):
        item = graph.get_node(source)
        _print(f"  <- {item.path if item and item.path else source}")


@app.command("search")
def search(
    query: Annotated[str, typer.Argument(help="Task or search query.")],
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 20,
    path: Annotated[
        str | None, typer.Option("--path", help="Restrict results to a path prefix.")
    ] = None,
    explain: Annotated[bool, typer.Option("--explain", help="Show score explanations.")] = False,
) -> None:
    """Search indexed repository context using lexical and graph signals."""
    database_path = _require_index()
    results = RetrievalEngine(database_path).search(
        RetrievalQuery(task=query, max_results=sys.maxsize if path else limit)
    )
    if path:
        results = [result for result in results if result.path.startswith(path)][:limit]
    _print("Context Hub Search")
    _print(f"Query: {query}\n")
    if not results:
        _print("No relevant indexed context found.")
        return
    for position, result in enumerate(results, 1):
        _print(f"{position}. {result.path}" + (f" :: {result.symbol}" if result.symbol else ""))
        _print(f"   Score: {result.score:.2f}")
        _print(f"   Signals: {', '.join(result.signals)}")
        _print(f"   Reason: {'; '.join(result.reasons)}")
        _print(f"   Estimated tokens: {result.estimated_tokens}")
        if explain:
            _print("   Score breakdown: " + ", ".join(result.signals))


@app.command("benchmark-validate")
def benchmark_validate(
    dataset: Annotated[Path | None, typer.Option("--dataset", help="Benchmark JSON path.")] = None,
    repository: Annotated[
        Path, typer.Option("--repository", help="Repository to verify expected evidence against.")
    ] = Path("."),
) -> None:
    """Validate and summarize the offline retrieval benchmark dataset."""
    try:
        loaded = load_dataset(dataset)
        errors = verify_expected_evidence(loaded, repository)
    except Exception as exc:
        _print(f"Benchmark validation failed: {exc}", style="red")
        raise typer.Exit(code=1) from exc
    data = summarize(loaded)
    _print(f"Benchmark: {data['name']} (v{data['version']})")
    _print(f"Tasks: {data['tasks']} | Ambiguous: {data['ambiguous']}")
    if errors:
        for error in errors:
            _print(f"Error: {error}", style="red")
        raise typer.Exit(code=1)
    _print("Dataset and expected repository evidence are valid.", style="green")


@eval_app.command("retrieval")
def eval_retrieval(
    k: Annotated[
        list[int], typer.Option("--k", min=1, help="Positive cutoff; repeat for multiple K values.")
    ] = [1, 3, 5],
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("--output", help="Write JSON results to this file.")
    ] = None,
    dataset: Annotated[Path | None, typer.Option("--dataset", help="Benchmark JSON path.")] = None,
) -> None:
    """Evaluate retrieval against the offline benchmark dataset."""
    root = Path.cwd()
    database_path = _require_index()
    try:
        loaded = load_dataset(dataset)
        errors = verify_expected_evidence(loaded, root)
        if errors:
            raise ValueError("; ".join(errors))
        report = evaluate_dataset(
            loaded,
            RetrievalEngine(database_path),
            k,
            index_metadata=index_metadata(database_path, root),
        )
        if output:
            output.write_text(report.to_json() + "\n", encoding="utf-8")
    except Exception as exc:
        _print(f"Retrieval evaluation failed: {exc}", style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(report.to_json())
    else:
        _print(render_summary(report))
        if output:
            _print(f"JSON results: {output}")


@eval_app.command("packets")
def eval_packets(
    max_files: Annotated[int, typer.Option("--max-files", min=1, max=100)] = 10,
    max_tokens: Annotated[int, typer.Option("--max-tokens", min=1)] = 6000,
    max_characters: Annotated[int, typer.Option("--max-characters", min=1)] = 24000,
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("--output", help="Write JSON results to this file.")
    ] = None,
    dataset: Annotated[Path | None, typer.Option("--dataset", help="Benchmark JSON path.")] = None,
) -> None:
    """Evaluate actual context packets against the offline benchmark dataset."""
    root = Path.cwd()
    database_path = _require_index()
    try:
        loaded = load_dataset(dataset)
        errors = verify_expected_evidence(loaded, root)
        if errors:
            raise ValueError("; ".join(errors))
        budget = ContextBudget(
            max_files=max_files, max_tokens=max_tokens, max_characters=max_characters
        )
        builder = ContextOrchestrator(root, MockProvider(), budget=budget)
        report = evaluate_packets(
            loaded, builder, budget, index_metadata=index_metadata(database_path, root)
        )
        if output:
            output.write_text(report.to_json() + "\n", encoding="utf-8")
    except Exception as exc:
        _print(f"Packet evaluation failed: {exc}", style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(report.to_json())
    else:
        _print(render_packet_summary(report))
        if output:
            _print(f"JSON results: {output}")


@eval_app.command("performance")
def eval_performance(
    repository: Annotated[
        Path,
        typer.Option("--repository", help="Repository to copy into isolated benchmark fixtures."),
    ] = Path("."),
    repeats: Annotated[int, typer.Option("--repeats", min=1, max=100)] = 3,
    warmups: Annotated[int, typer.Option("--warmups", min=0, max=20)] = 1,
    max_files: Annotated[int, typer.Option("--max-files", min=1, max=100)] = 10,
    max_tokens: Annotated[int, typer.Option("--max-tokens", min=1)] = 6000,
    max_characters: Annotated[int, typer.Option("--max-characters", min=1)] = 24000,
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("--output", help="Write JSON results to this file.")
    ] = None,
    dataset: Annotated[Path | None, typer.Option("--dataset", help="Benchmark JSON path.")] = None,
) -> None:
    """Measure isolated indexing, retrieval, packet, and incremental performance."""
    try:
        validate_repeats(repeats, warmups)
        source = repository.resolve()
        if not source.is_dir():
            raise ValueError(f"repository does not exist: {source}")
        loaded = load_dataset(dataset)
        errors = verify_expected_evidence(loaded, source)
        if errors:
            raise ValueError("; ".join(errors))
        report = run_performance_benchmark(
            source,
            loaded,
            repeats=repeats,
            warmups=warmups,
            budget=ContextBudget(
                max_files=max_files, max_tokens=max_tokens, max_characters=max_characters
            ),
        )
        if output:
            output.write_text(report.to_json() + "\n", encoding="utf-8")
    except Exception as exc:
        _print(f"Performance benchmark failed: {exc}", style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(report.to_json())
    else:
        _print(render_performance_summary(report))
        if output:
            _print(f"JSON results: {output}")


@eval_app.command("agent")
def eval_agent(
    repository: Annotated[
        Path,
        typer.Option("--repository", help="Repository used for objective path and symbol checks."),
    ] = Path("."),
    artifacts: Annotated[
        Path | None,
        typer.Option("--artifacts", help="JSON artifact bundle keyed by agent task ID."),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("--output", help="Write JSON results to this file.")
    ] = None,
    dataset: Annotated[
        Path | None, typer.Option("--dataset", help="Agent benchmark JSON path.")
    ] = None,
) -> None:
    """Evaluate offline agent plans, proposals, and validation reports."""
    try:
        root = repository.resolve()
        if not root.is_dir():
            raise ValueError(f"repository does not exist: {root}")
        loaded = AgentTaskDataset.load(
            dataset or Path(__file__).with_name("data") / "agent_benchmark_v1.json"
        )
        artifact_data = json.loads(artifacts.read_text(encoding="utf-8")) if artifacts else {}
        if not isinstance(artifact_data, dict):
            raise ValueError("artifact bundle must be a JSON object keyed by task ID")
        report = evaluate_agent_dataset(loaded, root, artifacts=artifact_data)
        if output:
            output.write_text(report.to_json() + "\n", encoding="utf-8")
    except Exception as exc:
        _print(f"Agent evaluation failed: {exc}", style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(report.to_json())
    else:
        _print(render_agent_summary(report))
        if output:
            _print(f"JSON results: {output}")


@eval_app.command("all")
def eval_all(
    repository: Annotated[
        Path, typer.Option("--repository", help="Repository to evaluate.")
    ] = Path("."),
    suite: Annotated[
        list[str], typer.Option("--suite", help="Suite to run; repeat to select several.")
    ] = list(SUITES),
    baseline: Annotated[
        Path | None, typer.Option("--baseline", help="Previously saved unified JSON report.")
    ] = None,
    save_baseline: Annotated[
        Path | None, typer.Option("--save-baseline", help="Save this unified report as a baseline.")
    ] = None,
    k: Annotated[
        list[int],
        typer.Option("--k", min=1, help="Retrieval cutoff; repeat for multiple K values."),
    ] = [1, 3, 5],
    repeats: Annotated[int, typer.Option("--repeats", min=1, max=100)] = 3,
    warmups: Annotated[int, typer.Option("--warmups", min=0, max=20)] = 1,
    max_files: Annotated[int, typer.Option("--max-files", min=1, max=100)] = 10,
    max_tokens: Annotated[int, typer.Option("--max-tokens", min=1)] = 6000,
    min_retrieval_precision: Annotated[
        float | None, typer.Option("--min-retrieval-precision", min=0, max=1)
    ] = None,
    min_packet_coverage: Annotated[
        float | None, typer.Option("--min-packet-coverage", min=0, max=1)
    ] = None,
    max_budget_violation_rate: Annotated[
        float | None, typer.Option("--max-budget-violation-rate", min=0, max=1)
    ] = None,
    max_latency_regression: Annotated[
        float | None, typer.Option("--max-latency-regression", min=0)
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("--output", help="Write JSON report to this file.")
    ] = None,
) -> None:
    """Run selected offline evaluation suites and optional regression gates."""
    try:
        gates = {
            key: value
            for key, value in {
                "min_retrieval_precision": min_retrieval_precision,
                "min_packet_coverage": min_packet_coverage,
                "max_budget_violation_rate": max_budget_violation_rate,
                "max_latency_regression": max_latency_regression,
            }.items()
            if value is not None
        }
        report = run_unified_evaluation(
            repository,
            suites=suite,
            baseline=baseline,
            repeats=repeats,
            warmups=warmups,
            ks=k,
            budget=ContextBudget(max_files=max_files, max_tokens=max_tokens),
            gates=gates,
        )
        if save_baseline:
            save_baseline.write_text(report.to_json() + "\n", encoding="utf-8")
        if output:
            output.write_text(report.to_json() + "\n", encoding="utf-8")
    except Exception as exc:
        _print(f"Unified evaluation failed: {exc}", style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(report.to_json())
    else:
        _print(render_unified_summary(report))
    if report.quality_gate_failures or report.failures or report.blocked:
        raise typer.Exit(code=1)


@provider_app.command("status")
def provider_status() -> None:
    """Show optional hosted-provider settings without making a network request."""
    try:
        settings = ProviderSettings.from_env()
        if settings.provider is None:
            _print("Provider: none (local only)")
            _print("Hosted models are optional. To enable NVIDIA, set:")
            _print("  CONTEXT_HUB_PROVIDER=nvidia")
            _print("  NVIDIA_API_KEY=<your key>")
            return
        get_provider(settings)
    except ProviderError as exc:
        _print(str(exc), style="red")
        raise typer.Exit(code=1) from exc
    _print(f"Provider: {settings.provider.title()}")
    _print(f"Model: {settings.model}")
    _print(f"API key: {'configured' if settings.api_key else 'missing'}")
    _print(f"Endpoint: {settings.base_url}")


@app.command()
def analyze(
    task: Annotated[str, typer.Argument(help="Developer task to analyze.")],
    limit: Annotated[int, typer.Option("--limit", min=1, max=50)] = 10,
    hosted: Annotated[bool, typer.Option("--hosted", help=HOSTED_HELP)] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
) -> None:
    """Find the files and symbols most relevant to a task, using the local index."""
    try:
        if hosted:
            settings = ProviderSettings.from_env()
            provider = get_provider(settings)
            _require_index()
            result = analyze_task(task, provider, Path.cwd(), settings=settings, limit=limit)
        else:
            _require_index()
            result = analyze_locally(task, Path.cwd(), limit=limit)
    except typer.Exit:
        raise
    except Exception as exc:
        _print(str(exc), style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(result.model_dump_json(indent=2))
        return
    _print("Task Analysis")
    _print(
        f"Type: {result.task_type}\nDomains: {', '.join(result.domains) or 'none'}\nKeywords: {', '.join(result.keywords) or 'none'}\nLikely Files: {', '.join(result.likely_files) or 'none'}\nLikely Symbols: {', '.join(result.likely_symbols) or 'none'}\nRequired Context: {', '.join(result.required_context) or 'none'}\nAmbiguities: {', '.join(result.ambiguities) or 'none'}\nConfidence: {result.confidence:.2f}\nReasoning: {result.reasoning}"
    )


@app.command("pack")
def pack(
    task: Annotated[str, typer.Argument(help="Developer task for context assembly.")],
    max_files: Annotated[int, typer.Option("--max-files", min=1, max=100)] = 10,
    max_tokens: Annotated[int, typer.Option("--max-tokens", min=100)] = 6000,
    no_llm: Annotated[
        bool,
        typer.Option("--no-llm", help="Local analysis only. This is the default."),
    ] = False,
    hosted: Annotated[bool, typer.Option("--hosted", help=HOSTED_HELP)] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
) -> None:
    """Assemble a bounded, evidence-backed context packet."""
    try:
        if hosted and no_llm:
            raise ValueError("Use either --hosted or --no-llm, not both.")
        provider = get_provider() if hosted else MockProvider()
        _require_index()
        packet = ContextOrchestrator(
            Path.cwd(),
            provider,
            budget=ContextBudget(max_files=max_files, max_tokens=max_tokens),
        ).build(task)
    except typer.Exit:
        raise
    except Exception as exc:
        _print(str(exc), style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(packet.model_dump_json(indent=2))
        return
    _print("Context Packet")
    _print(
        f"Task: {packet.task}\nFiles: {packet.statistics.files_selected}\nEstimated tokens: {packet.statistics.estimated_tokens}"
    )
    for item in packet.files:
        _print(f"  {item.path} ({item.score:.2f}): {item.reason}")


@agent_app.command("propose")
def agent_propose(
    task: Annotated[str, typer.Argument(help="Coding task for a reviewable patch proposal.")],
    max_files: Annotated[int, typer.Option("--max-files", min=1, max=100)] = 10,
    max_tokens: Annotated[int, typer.Option("--max-tokens", min=100, max=100000)] = 6000,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir", help="Safe directory inside the repository for the patch artifact."
        ),
    ] = None,
    filename: Annotated[str, typer.Option("--filename")] = "proposal.patch",
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Generate a validated patch proposal without applying it."""
    try:
        root = Path.cwd()
        provider = get_provider()
        agent_task = AgentTask(task=task, max_files=max_files, max_tokens=max_tokens)
        generator = ProposalGenerator(root, provider, limits=ProposalLimits(max_files=max_files))
        proposal = generator.generate(agent_task)
        saved = (
            generator.save(proposal, output_dir or (root / ".context-hub" / "proposals"), filename)
            if output_dir
            else None
        )
    except Exception as exc:
        _print(str(exc), style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(proposal.model_dump_json(indent=2))
    else:
        _print("Change Proposal")
        _print(f"Summary: {proposal.summary}\nRationale: {proposal.rationale}")
        _print("Files: " + ", ".join(item.path for item in proposal.files))
        if proposal.validation_recommendations:
            _print("Validation recommendations: " + "; ".join(proposal.validation_recommendations))
    if saved:
        _print(f"Saved proposal artifact: {saved}")


@agent_app.command("validate")
def agent_validate(
    proposal_file: Annotated[Path, typer.Argument(help="Saved unified-diff proposal file.")],
    execute: Annotated[
        bool, typer.Option("--execute", help="Explicitly opt in to approved checks.")
    ] = False,
    check: Annotated[
        list[CheckKind] | None,
        typer.Option("--check", help="Approved check: pytest or py_compile."),
    ] = None,
    path: Annotated[
        str | None, typer.Option("--path", help="Repository-relative Python path for py_compile.")
    ] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Validate a saved proposal; checks are structural unless --execute is supplied."""
    try:
        root = Path.cwd()
        artifact = proposal_file.resolve()
        if not artifact.is_file() or not artifact.is_relative_to(root):
            raise ValueError("proposal file must be inside the repository")
        text = artifact.read_text(encoding="utf-8")
        chunks = [chunk.strip() for chunk in text.split("\n\n--- ") if chunk.strip()]
        files = []
        for chunk in chunks:
            patch_text = chunk if chunk.startswith("--- ") else "--- " + chunk
            header = patch_text.splitlines()[0][4:].split("\t")[0].removeprefix("a/")
            files.append(ProposedFileDiff(path=header, patch=patch_text))
        proposal = ChangeProposal(
            summary="Saved proposal", rationale="Validation of saved unified diff", files=files
        )
        checks = [ValidationCheck(kind=item, path=path) for item in (check or [])]
        report = ProposalValidator(root).validate(
            proposal, ValidationRequest(checks=checks, execute=execute)
        )
    except Exception as exc:
        _print(str(exc), style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(report.model_dump_json(indent=2))
        return
    _print(f"Validation: {report.status.value} ({report.proposal_id})")
    for item in report.static_validation:
        _print(f"  Static: {item}")
    for item in report.checks:
        _print(
            f"  {item.kind.value}: {item.status.value}"
            + (f" (exit {item.exit_code})" if item.exit_code is not None else "")
        )
    if report.failure_output:
        _print(report.failure_output)


@app.command("agent-plan")
def agent_plan(
    task: Annotated[str, typer.Argument(help="Coding task to turn into a repository-aware plan.")],
    max_files: Annotated[int, typer.Option("--max-files", min=1, max=100)] = 10,
    max_tokens: Annotated[int, typer.Option("--max-tokens", min=100, max=100000)] = 6000,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Create a validated, read-only implementation plan from repository context."""
    try:
        plan = AgentHarness(Path.cwd(), get_provider()).plan_repository_task(
            AgentTask(task=task, max_files=max_files, max_tokens=max_tokens)
        )
    except Exception as exc:
        _print(str(exc), style="red")
        raise typer.Exit(code=1) from exc
    if json_output:
        _print_json(plan.model_dump_json(indent=2))
        return
    _print("Repository-Aware Agent Plan")
    _print(f"Summary: {plan.summary}\nObjective: {plan.objective}")
    for step in plan.steps:
        _print(f"{step.id}: {step.description}")


if __name__ == "__main__":
    app()
