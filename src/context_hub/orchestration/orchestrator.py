from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from ..analysis import analyze_task
from ..graph import CodeGraph, RelationshipType, build_code_graph
from ..providers import LLMProvider
from ..providers.config import ProviderSettings
from ..providers.models import GenerationRequest, TaskAnalysis
from ..providers.prompts import SYSTEM_PROMPT
from ..retrieval import RetrievalEngine
from ..scanner import scan_repository
from .models import ContextBudget, ContextEvidence, ContextPacket, ContextPlan, ContextStatistics

GRAPH_DECAY = 0.5
MIN_EXCERPT_TOKENS = 100


class ContextOrchestrator:
    """Coordinates existing repository intelligence into a bounded context packet."""

    def __init__(
        self,
        root: Path,
        provider: LLMProvider,
        *,
        budget: ContextBudget | None = None,
        settings: ProviderSettings | None = None,
    ):
        self.root = root.resolve()
        self.provider = provider
        self.budget = budget or ContextBudget()
        # Local packets must not depend on AI provider environment variables.
        self.settings = settings or (
            ProviderSettings.from_env() if getattr(provider, "hosted", True) else ProviderSettings()
        )

    def build(self, task: str, *, limit: int = 20) -> ContextPacket:
        # Keep the analysis prompt bounded like `ctx analyze`; the larger limit
        # remains available for the subsequent retrieval and graph assembly.
        analysis = analyze_task(
            task, self.provider, self.root, self.settings, limit=min(limit, 10), compact_prompt=True
        )
        repository = scan_repository(self.root)
        indexed_paths = {item.path for item in repository.files}
        graph = build_code_graph(repository)
        queries = _queries(task, analysis)
        results = _merge_results(self.root, queries, limit)
        plan = _make_plan(task, analysis, results, indexed_paths, self.budget)
        graph_items = _expand(
            graph,
            plan.candidate_paths,
            plan.graph_hops,
            plan.include_dependencies,
            plan.include_dependents,
        )
        evidence = _evidence(
            results, graph_items, self.root, indexed_paths, priority_paths=analysis.likely_files
        )
        reasoning = self._reason(evidence, analysis)
        if reasoning:
            evidence = _apply_reasoning(
                evidence, reasoning, indexed_paths, priority_paths=analysis.likely_files
            )
        selected = _budget(evidence, self.budget)
        return _packet(
            task,
            analysis,
            plan,
            selected,
            len(repository.files),
            len(graph.node_data),
            self.root,
            graph_items,
            self.budget,
            {item.path: item.parsed.symbols for item in repository.files if item.parsed},
        )

    def _reason(
        self, evidence: list[ContextEvidence], analysis: TaskAnalysis
    ) -> dict[str, object] | None:
        supplied = [e.model_dump(exclude={"content"}) for e in evidence[:20]]
        prompt = json.dumps(
            {"task_analysis": analysis.model_dump(), "evidence": supplied}, sort_keys=True
        )
        try:
            response = self.provider.generate(
                GenerationRequest(
                    system=SYSTEM_PROMPT
                    + " Only reference supplied evidence paths. Return JSON with priority_paths, important_symbols, missing_context, constraints, reasoning.",
                    user=prompt[: self.settings.max_context_chars],
                    model=self.settings.model,
                    temperature=self.settings.temperature,
                    max_tokens=self.settings.max_tokens,
                )
            )
            data = json.loads(response.text)
            allowed = {e.path for e in evidence}
            data["priority_paths"] = [p for p in data.get("priority_paths", []) if p in allowed]
            data["important_symbols"] = [
                s for s in data.get("important_symbols", []) if any(e.symbol == s for e in evidence)
            ]
            return data
        except (ValueError, TypeError, AttributeError):
            # Unusable advice is optional; a failed request is not and must reach the user.
            return None


def _queries(task: str, analysis: TaskAnalysis) -> list[str]:
    values = [task, *analysis.domains, *analysis.keywords, *analysis.required_context]
    return list(dict.fromkeys(v.strip() for v in values if v.strip()))[:8]


def _merge_results(root: Path, queries: list[str], limit: int):
    db = root / ".context-hub" / "index.db"
    if not db.is_file():
        return []
    merged = {}
    engine = RetrievalEngine(db)
    for query in queries:
        for result in engine.rank_files(query, limit):
            old = merged.get(result.item_id)
            if old is None or result.score > old.score:
                merged[result.item_id] = result
    return sorted(merged.values(), key=lambda r: (-r.score, r.path, r.symbol or ""))


def _make_plan(task, analysis, results, paths, budget):
    candidates = [r.path for r in results if r.path in paths]
    candidates += [p for p in analysis.likely_files if p in paths and p not in candidates]
    return ContextPlan(
        task=task,
        task_type=analysis.task_type,
        domains=analysis.domains,
        queries=_queries(task, analysis),
        candidate_paths=candidates,
        required_symbols=analysis.likely_symbols,
        graph_hops=min(budget.max_graph_hops, 2),
        constraints=analysis.constraints,
        reasoning=analysis.reasoning,
    )


def _expand(graph: CodeGraph, paths, hops, deps, dependents):
    neighbors: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for edge in sorted(graph.edges, key=lambda e: (e.source, e.target, e.kind)):
        if edge.kind not in {RelationshipType.DEPENDS_ON, RelationshipType.IMPORTS}:
            continue
        if deps:
            neighbors[edge.source].append((edge.target, edge.kind))
        if dependents and not (deps and edge.source == edge.target):
            neighbors[edge.target].append((edge.source, edge.kind))
    found = []
    for path in sorted(set(paths)):
        frontier = {f"file:{path}"}
        for distance in range(1, hops + 1):
            next_nodes = set()
            for current in sorted(frontier):
                for target, kind in neighbors.get(current, ()):
                    next_nodes.add(target)
                    item = graph.get_node(target)
                    if item and item.path:
                        found.append((item.path, kind, distance, path))
            frontier = next_nodes
    return found


def _estimated_tokens(path: Path) -> int:
    try:
        return max(1, path.stat().st_size // 4)
    except OSError:
        return 1


def _evidence(results, graph_items, root, paths, priority_paths=()):
    evidence = [
        ContextEvidence(
            id=r.item_id,
            path=r.path,
            symbol=r.symbol,
            source="retrieval",
            score=min(1, r.score),
            reason="; ".join(r.reasons) or "retrieval match",
            estimated_tokens=r.estimated_tokens,
            metadata=r.metadata,
        )
        for r in results
        if r.path in paths
    ]
    priorities = set(priority_paths)
    for item in evidence:
        if item.path in priorities:
            item.score = min(1, item.score + 0.25)
            item.reason += "; explicit task-analysis candidate"
    for path in sorted(priorities - {e.path for e in evidence}):
        if path not in paths:
            continue
        file_path = (root / path).resolve()
        if not file_path.is_file() or not file_path.is_relative_to(root):
            continue
        evidence.append(
            ContextEvidence(
                id=f"analysis:{path}",
                path=path,
                source="analysis",
                score=0.9,
                reason="Explicit task-analysis candidate",
                estimated_tokens=_estimated_tokens(file_path),
                metadata={"candidate": True},
            )
        )
    # A linked file is only as relevant as the match that led to it.
    scores = {e.path: e.score for e in evidence}
    seen_paths = set(scores)
    for path, edge, distance, source in sorted(
        graph_items, key=lambda item: (-scores.get(item[3], 1.0) * GRAPH_DECAY ** item[2], item[0])
    ):
        if path not in seen_paths:
            evidence.append(
                ContextEvidence(
                    id=f"graph:{source}:{path}:{distance}",
                    path=path,
                    source="graph",
                    score=scores.get(source, 1.0) * GRAPH_DECAY**distance,
                    reason=f"{edge} related to {source}",
                    distance=distance,
                    estimated_tokens=_estimated_tokens(root / path),
                    metadata={"edge": str(edge)},
                )
            )
            seen_paths.add(path)
    return sorted(
        evidence, key=lambda e: (0 if e.path in priorities else 1, -e.score, e.path, e.symbol or "")
    )


def _apply_reasoning(evidence, reasoning, paths, priority_paths=()):
    priorities = set(priority_paths) | set(reasoning.get("priority_paths", []))
    for item in evidence:
        if item.path in priorities:
            item.score = min(1, item.score + 0.1)
            item.reason += "; model priority"
    return sorted(
        evidence, key=lambda e: (0 if e.path in priorities else 1, -e.score, e.path, e.symbol or "")
    )


def _token_limit(budget: ContextBudget) -> int:
    if budget.max_characters is None:
        return budget.max_tokens
    return min(budget.max_tokens, budget.max_characters // 4)


def _allowance(item, used: int, limit: int) -> int:
    """Return the tokens a file may use, or 0 when it does not fit.

    A file that does not fit whole may still contribute an excerpt of its matching
    symbols, using at most half of the budget.
    """
    remaining = limit - used
    if item.estimated_tokens <= remaining:
        return item.estimated_tokens
    if item.metadata.get("matched_symbols") and remaining >= MIN_EXCERPT_TOKENS:
        return min(remaining, limit // 2)
    return 0


def _budget(evidence, budget):
    selected = []
    files = set()
    tokens = 0
    limit = _token_limit(budget)
    for item in evidence:
        if item.path in files or len(files) >= budget.max_files:
            continue
        allowance = _allowance(item, tokens, limit)
        if not allowance:
            continue
        files.add(item.path)
        selected.append(item)
        tokens += allowance
    return selected


def _excerpt(content: str, names, symbols, max_chars: int) -> tuple[str, list[list[int]]]:
    """Return the source of the named symbols, best match first, within a size limit."""
    lines = content.splitlines()
    starts = sorted({symbol.start_line for symbol in symbols})
    chosen: set[int] = set()
    used = 0
    for name in names:
        for symbol in (item for item in symbols if item.name == name):
            end = symbol.end_line
            if end == symbol.start_line:
                # Pattern-based parsers know only the first line; stop at the next symbol.
                end = next((start - 1 for start in starts if start > end), len(lines))
            for number in range(symbol.start_line, min(end, len(lines)) + 1):
                if number in chosen:
                    continue
                # Reserve room for a "[lines a-b]" marker before each new block.
                cost = len(lines[number - 1]) + 1 + (0 if number - 1 in chosen else 24)
                if used + cost > max_chars:
                    break
                chosen.add(number)
                used += cost
    ranges: list[list[int]] = []
    for number in sorted(chosen):
        if ranges and ranges[-1][1] == number - 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    blocks = [
        f"[lines {first}-{last}]\n" + "\n".join(lines[first - 1 : last]) for first, last in ranges
    ]
    return "\n".join(blocks), ranges


def _packet(
    task, analysis, plan, evidence, considered, graph_count, root, graph_items, budget, symbols=None
):
    safe = []
    selected_paths = set()
    actual_tokens = 0
    limit = _token_limit(budget)
    for item in evidence:
        if item.path in selected_paths:
            continue
        path = (root / item.path).resolve()
        if (
            not path.is_relative_to(root)
            or path.name.startswith(".env")
            or path.name in {"credentials", "secrets"}
            or path.suffix.lower() in {".pem", ".key", ".p12"}
        ):
            continue
        if path.is_file():
            content = path.read_text(encoding="utf-8", errors="replace")
            item.estimated_tokens = max(1, len(content) // 4)
            if len(selected_paths) >= budget.max_files:
                continue
            allowance = _allowance(item, actual_tokens, limit)
            if not allowance:
                continue
            if allowance < item.estimated_tokens:
                content, ranges = _excerpt(
                    content,
                    item.metadata["matched_symbols"],
                    (symbols or {}).get(item.path, []),
                    allowance * 4,
                )
                if not content:
                    continue
                item.estimated_tokens = max(1, len(content) // 4)
                item.metadata = {**item.metadata, "excerpt_lines": ranges}
                item.reason += "; excerpt, file exceeds the size limit"
            item.content = content
            safe.append(item)
            selected_paths.add(item.path)
            actual_tokens += item.estimated_tokens
    sections = [f"# Task\n\n{task}", "# Relevant Files"]
    for item in safe:
        sections.append(f"## {item.path}\n\nReason: {item.reason}\n\n```\n{item.content}\n```")
    stats = ContextStatistics(
        files_considered=considered,
        files_selected=len({e.path for e in safe}),
        graph_nodes_considered=graph_count,
        graph_nodes_selected=len({e.path for e in safe if e.source == "graph"}),
        estimated_tokens=sum(e.estimated_tokens for e in safe),
    )
    return ContextPacket(
        task=task,
        task_analysis=analysis,
        context_plan=plan,
        files=safe,
        graph_evidence=[e for e in safe if e.source == "graph"],
        constraints=analysis.constraints,
        assembled_context="\n\n".join(sections),
        statistics=stats,
    )
