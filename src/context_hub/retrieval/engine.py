from __future__ import annotations

import math
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from .models import RetrievalConfig, RetrievalQuery, RetrievalResult
from .query import normalize_query, tokenize

COVERAGE_WEIGHT = 0.6
BEST_NAME_WEIGHT = 0.4
IMPORT_WEIGHT = 0.1
TEST_FILE_FACTOR = 0.5
MAX_MATCHED_SYMBOLS = 8
WORD_ENDINGS = frozenset("e ed er ers es ing ion ions ies or ors s y".split())
QUESTION_WORDS = frozenset(
    "are be can could do does how i is it should what when where which who why would".split()
)


def _same_word(left: str, right: str) -> bool:
    """Match simple inflections such as config/configured, but not context/content."""
    if left == right:
        return True
    shared = 0
    for a, b in zip(left, right):
        if a != b:
            break
        shared += 1
    if shared < 4:
        return False
    endings = {left[shared:], right[shared:]}
    if "" in endings:
        return abs(len(left) - len(right)) <= 4
    return endings <= WORD_ENDINGS


def _matched_terms(terms: list[str], text: str) -> set[str]:
    words = set(tokenize(text))
    return {term for term in terms if any(_same_word(term, word) for word in words)}


def _is_test_path(path: str) -> bool:
    parts = PurePosixPath(path.lower())
    return (
        not {"test", "tests", "__tests__"}.isdisjoint(parts.parts[:-1])
        or parts.name.startswith("test_")
        or parts.stem.endswith(("_test", ".test", ".spec"))
    )


def _tokens_match(left: str, right: str) -> bool:
    if left == right:
        return True
    common = 0
    for a, b in zip(left, right):
        if a != b:
            break
        common += 1
    return common >= 4 and abs(len(left) - len(right)) <= 3


class RetrievalEngine:
    """Search indexed metadata without reading or parsing repository source."""

    def __init__(self, database_path: Path, config: RetrievalConfig | None = None):
        self.database_path = database_path
        self.config = config or RetrievalConfig()

    def _load(self) -> tuple[list[sqlite3.Row], list[sqlite3.Row], list[sqlite3.Row]]:
        try:
            connection = sqlite3.connect(self.database_path)
            connection.row_factory = sqlite3.Row
        except sqlite3.Error as exc:
            raise RuntimeError("Unable to open Context Hub index. Run `ctx index` first.") from exc
        try:
            files = connection.execute("SELECT * FROM files").fetchall()
            symbols = connection.execute("SELECT * FROM symbols").fetchall()
            imports = connection.execute(
                "SELECT i.*, f.relative_path FROM imports i JOIN files f ON f.id=i.file_id"
            ).fetchall()
        finally:
            connection.close()
        return files, symbols, imports

    def search(self, query: RetrievalQuery | str) -> list[RetrievalResult]:
        query = RetrievalQuery(task=query, config=self.config) if isinstance(query, str) else query
        terms = normalize_query(query.task)
        if not terms:
            return []
        files, symbols, imports = self._load()
        candidates: dict[str, RetrievalResult] = {}
        for file in files:
            path_tokens = set(tokenize(file["relative_path"]))
            import_tokens = set(
                tokenize(
                    " ".join(
                        row["imported_name"] for row in imports if row["file_id"] == file["id"]
                    )
                )
            )
            matched = {
                term
                for term in terms
                if any(_tokens_match(term, candidate) for candidate in path_tokens | import_tokens)
            }
            score = min(1.0, len(matched) / max(1, len(terms)) * self.config.path_weight)
            signals = ["path_match"] if matched else []
            reasons = [f"Path/import token match: {', '.join(sorted(matched))}"] if matched else []
            candidates[f"file:{file['relative_path']}"] = RetrievalResult(
                item_id=f"file:{file['relative_path']}",
                path=file["relative_path"],
                score=score,
                signals=signals,
                reasons=reasons,
                metadata={"language": file["language"], "size": file["size"]},
                estimated_characters=file["size"],
                estimated_tokens=max(1, file["size"] // 4),
            )
        direct_paths: set[str] = set()
        for symbol in symbols:
            file = next((row for row in files if row["id"] == symbol["file_id"]), None)
            if not file:
                continue
            symbol_tokens = set(tokenize(symbol["name"]))
            matched = set(terms) & symbol_tokens
            if not matched:
                continue
            path = file["relative_path"]
            direct_paths.add(path)
            item_id = f"symbol:{path}:{symbol['name']}:{symbol['start_line']}"
            score = min(
                1.0,
                self.config.exact_symbol_weight
                + len(matched) / max(1, len(terms)) * self.config.token_weight,
            )
            candidates[item_id] = RetrievalResult(
                item_id=item_id,
                item_type="symbol",
                path=path,
                symbol=symbol["name"],
                score=score,
                signals=["symbol_match"],
                reasons=[f"Symbol token match: {symbol['name']}"],
                metadata={"kind": symbol["kind"], "line": symbol["start_line"]},
                estimated_characters=file["size"],
                estimated_tokens=max(1, file["size"] // 4),
            )
        # Add bounded structural context around directly matched files.
        for row in imports:
            source = row["relative_path"]
            target = next(
                (f["relative_path"] for f in files if f["id"] == row["resolved_target_file_id"]),
                None,
            )
            if not target:
                continue
            if source in direct_paths and f"file:{target}" in candidates:
                candidates[f"file:{target}"].score = min(
                    1.0, candidates[f"file:{target}"].score + self.config.graph_weight
                )
                candidates[f"file:{target}"].signals.append("dependency_match")
                candidates[f"file:{target}"].reasons.append(
                    f"Dependency of directly matched file: {source}"
                )
            if target in direct_paths and f"file:{source}" in candidates:
                candidates[f"file:{source}"].score = min(
                    1.0, candidates[f"file:{source}"].score + self.config.graph_weight
                )
                candidates[f"file:{source}"].signals.append("dependent_match")
                candidates[f"file:{source}"].reasons.append(
                    f"Dependent of directly matched file: {target}"
                )
        limit = query.max_results or self.config.max_results
        return sorted(
            (
                r
                for r in candidates.values()
                if r.score > 0 and r.signals and r.score >= self.config.minimum_score
            ),
            key=lambda r: (-r.score, r.path, r.symbol or ""),
        )[:limit]

    def rank_files(self, task: str, limit: int | None = None) -> list[RetrievalResult]:
        """Rank whole files for a task, returning one result per file.

        `search` ranks individual symbols, so files with many symbols can fill its
        results. Here each file is scored on the task words its path, symbols and
        imports cover. Words found in few files count more, and a single name that
        covers several words counts more than the same words spread across a file.
        """
        words = normalize_query(task)
        terms = [word for word in words if word not in QUESTION_WORDS] or words
        files, symbols, imports = self._load()
        names: dict[int, list[str]] = defaultdict(list)
        for row in symbols:
            names[row["file_id"]].append(row["name"])
        imported: dict[int, list[str]] = defaultdict(list)
        for row in imports:
            imported[row["file_id"]].append(row["imported_name"])

        matches: dict[int, tuple[set[str], dict[str, set[str]], set[str]]] = {}
        frequency: Counter[str] = Counter()
        for file in files:
            in_path = _matched_terms(terms, file["relative_path"])
            in_symbols = {
                name: found
                for name in dict.fromkeys(names[file["id"]])
                if (found := _matched_terms(terms, name))
            }
            in_imports = _matched_terms(terms, " ".join(imported[file["id"]]))
            matches[file["id"]] = (in_path, in_symbols, in_imports)
            frequency.update(in_path.union(*in_symbols.values()))
        weights = {term: math.log(1 + len(files) / count) for term, count in frequency.items()}
        total = sum(weights.values())
        if not total:
            return []

        def weigh(found: set[str]) -> float:
            return sum(weights.get(term, 0.0) for term in found) / total

        wants_tests = not {"test", "tests", "testing"}.isdisjoint(terms)
        results: list[RetrievalResult] = []
        for file in files:
            in_path, in_symbols, in_imports = matches[file["id"]]
            direct = in_path.union(*in_symbols.values())
            ranked_symbols = sorted(in_symbols, key=lambda name: -weigh(in_symbols[name]))
            symbol = ranked_symbols[0] if ranked_symbols else None
            best_name = max(weigh(in_path), weigh(in_symbols[symbol]) if symbol else 0.0)
            score = (
                COVERAGE_WEIGHT * weigh(direct)
                + BEST_NAME_WEIGHT * best_name
                + IMPORT_WEIGHT * weigh(in_imports - direct)
            )
            if not wants_tests and _is_test_path(file["relative_path"]):
                score *= TEST_FILE_FACTOR
            if score <= 0:
                continue
            signals, reasons = [], []
            for signal, label, found in (
                ("path_match", "Path", in_path),
                ("symbol_match", "Symbol", set().union(*in_symbols.values())),
                ("import_match", "Import", in_imports - direct),
            ):
                if found:
                    signals.append(signal)
                    reasons.append(f"{label} match: {', '.join(sorted(found))}")
            results.append(
                RetrievalResult(
                    item_id=f"file:{file['relative_path']}",
                    path=file["relative_path"],
                    symbol=symbol,
                    score=min(1.0, score),
                    signals=signals,
                    reasons=reasons,
                    metadata={
                        "language": file["language"],
                        "size": file["size"],
                        "matched_symbols": ranked_symbols[:MAX_MATCHED_SYMBOLS],
                    },
                    estimated_characters=file["size"],
                    estimated_tokens=max(1, file["size"] // 4),
                )
            )
        results.sort(key=lambda result: (-result.score, result.path))
        return results[:limit]
