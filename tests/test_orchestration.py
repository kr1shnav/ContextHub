from pathlib import Path

import pytest

from context_hub.orchestration import ContextOrchestrator
from context_hub.orchestration.models import ContextBudget, ContextPlan
from context_hub.orchestration.orchestrator import _apply_reasoning, _budget, _evidence, _packet
from context_hub.providers import MockProvider, ProviderError
from context_hub.providers.models import TaskAnalysis
from context_hub.retrieval.models import RetrievalResult
from context_hub.storage import index_repository


def test_explicit_candidate_path_is_materialized_and_prioritized(tmp_path: Path):
    (tmp_path / "orchestrator.py").write_text("class ContextOrchestrator: pass\n")
    result = _evidence([], [], tmp_path, {"orchestrator.py"}, priority_paths=["orchestrator.py"])
    assert len(result) == 1
    assert result[0].path == "orchestrator.py"
    assert result[0].source == "analysis"


def test_explicit_candidate_precedes_higher_scoring_non_candidate(tmp_path: Path):
    (tmp_path / "orchestrator.py").write_text("class ContextOrchestrator: pass\n")
    (tmp_path / "models.py").write_text("class ContextPacket: pass\n")
    result = _evidence(
        [
            RetrievalResult(
                item_id="models", path="models.py", score=1, reason="symbol", estimated_tokens=10
            )
        ],
        [],
        tmp_path,
        {"orchestrator.py", "models.py"},
        priority_paths=["orchestrator.py"],
    )
    assert [item.path for item in result] == ["orchestrator.py", "models.py"]


def test_reasoning_resort_preserves_explicit_candidate_priority():
    evidence = [
        RetrievalResult(item_id="models", path="models.py", score=1, reason="symbol"),
        RetrievalResult(
            item_id="orchestrator", path="orchestrator.py", score=0.9, reason="candidate"
        ),
    ]
    result = _apply_reasoning(
        evidence, {"priority_paths": []}, set(), priority_paths=["orchestrator.py"]
    )
    assert [item.path for item in result] == ["orchestrator.py", "models.py"]


def test_packet_selects_explicit_implementation_when_it_fits_budget(tmp_path: Path):
    (tmp_path / "orchestrator.py").write_text(
        "class ContextOrchestrator:\n    def build(self):\n        return ContextPacket()\n"
    )
    (tmp_path / "models.py").write_text("class ContextPacket: pass\n")
    evidence = _evidence(
        [
            RetrievalResult(
                item_id="models", path="models.py", score=1, reason="symbol", estimated_tokens=10
            )
        ],
        [],
        tmp_path,
        {"orchestrator.py", "models.py"},
        priority_paths=["orchestrator.py"],
    )
    analysis = TaskAnalysis(
        task="explain", task_type="explanation", confidence=0.5, reasoning="test"
    )
    packet = _packet(
        "explain",
        analysis,
        ContextPlan(task="explain", task_type="explanation"),
        evidence,
        2,
        2,
        tmp_path,
        [],
        ContextBudget(max_files=3, max_tokens=100),
    )
    assert [item.path for item in packet.files] == ["orchestrator.py", "models.py"]
    assert packet.statistics.files_selected == 2
    assert packet.statistics.graph_nodes_selected == 0


def test_evidence_deduplication_and_graph_counts_use_unique_paths(tmp_path: Path):
    (tmp_path / "a.py").write_text("x\n")
    result = _evidence(
        [],
        [("a.py", "imports", 1, "root.py"), ("a.py", "imports", 2, "other.py")],
        tmp_path,
        {"a.py"},
    )
    assert len(result) == 1
    assert len({item.path for item in result}) == 1


def test_budget_respects_file_and_token_limits():
    evidence = [
        RetrievalResult(item_id="a", path="a.py", score=1, reason="a", estimated_tokens=40),
        RetrievalResult(item_id="b", path="b.py", score=0.9, reason="b", estimated_tokens=40),
        RetrievalResult(item_id="c", path="c.py", score=0.8, reason="c", estimated_tokens=40),
    ]
    selected = _budget(evidence, ContextBudget(max_files=2, max_tokens=70))
    assert [item.path for item in selected] == ["a.py"]


def _pack(root: Path, task: str, **limits):
    index_repository(root)
    return ContextOrchestrator(root, MockProvider(), budget=ContextBudget(**limits)).build(task)


def test_direct_match_ranks_above_files_linked_to_weaker_matches(tmp_path: Path):
    (tmp_path / "billing.py").write_text("def compute_invoice_total():\n    pass\n")
    (tmp_path / "total.py").write_text("import alpha\nimport beta\n")
    (tmp_path / "alpha.py").write_text("x = 1\n")
    (tmp_path / "beta.py").write_text("x = 1\n")
    paths = [item.path for item in _pack(tmp_path, "How is the invoice total computed?").files]
    assert paths[0] == "billing.py"
    assert paths.index("total.py") < paths.index("alpha.py")


def test_many_symbols_in_one_file_do_not_use_up_the_budget(tmp_path: Path):
    many = "".join(f"def invoice_{number}():\n    pass\n" for number in range(40))
    (tmp_path / "invoices.py").write_text(many)
    (tmp_path / "invoice_store.py").write_text("def save():\n    pass\n")
    packet = _pack(tmp_path, "invoice store", max_tokens=600)
    assert {item.path for item in packet.files} == {"invoices.py", "invoice_store.py"}


def test_oversized_match_contributes_an_excerpt_within_budget(tmp_path: Path):
    filler = "".join(f"def helper_{number}():\n    return {number}\n\n" for number in range(400))
    target = "def cancel_subscription():\n    return 'cancelled'\n"
    (tmp_path / "service.py").write_text(filler + target)
    packet = _pack(tmp_path, "cancel subscription", max_tokens=500)
    assert [item.path for item in packet.files] == ["service.py"]
    item = packet.files[0]
    assert "return 'cancelled'" in item.content
    assert "helper_0" not in item.content
    assert item.metadata["excerpt_lines"] == [[1201, 1202]]
    assert "excerpt" in item.reason
    assert packet.statistics.estimated_tokens <= 500


def test_excerpt_uses_following_symbol_when_the_end_is_unknown(tmp_path: Path):
    filler = "".join(f"function helper{number}() {{\n}}\n" for number in range(400))
    (tmp_path / "app.js").write_text(
        "function openDialog() {\n  show();\n}\n" + filler, encoding="utf-8"
    )
    item = _pack(tmp_path, "open dialog", max_tokens=500).files[0]
    assert item.metadata["excerpt_lines"] == [[1, 3]]
    assert "show();" in item.content


def test_token_limit_above_the_default_is_honored(tmp_path: Path):
    body = "def report():\n" + "    value = 'some report text'\n" * 1000
    (tmp_path / "report.py").write_text(body)
    packet = _pack(tmp_path, "report", max_tokens=20000)
    assert packet.files[0].content == body
    limited = _pack(tmp_path, "report", max_tokens=20000, max_characters=4000)
    assert limited.statistics.estimated_tokens <= 1000


@pytest.mark.parametrize("second_reply", [ProviderError("rate limited"), "not json", "[]"])
def test_failed_selection_request_is_reported_but_unusable_advice_is_ignored(
    tmp_path: Path, second_reply
):
    (tmp_path / "report.py").write_text("def report():\n    pass\n")
    index_repository(tmp_path)

    class SecondReply(MockProvider):
        calls = 0

        def generate(self, request):
            self.calls += 1
            if self.calls == 1:
                return super().generate(request)
            if isinstance(second_reply, Exception):
                raise second_reply
            return super().generate(request).model_copy(update={"text": second_reply})

    orchestrator = ContextOrchestrator(tmp_path, SecondReply())
    if isinstance(second_reply, Exception):
        with pytest.raises(ProviderError, match="rate limited"):
            orchestrator.build("report")
    else:
        assert orchestrator.build("report").files[0].path == "report.py"
