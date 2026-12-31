"""Local commands must never contact, or be broken by, a hosted provider."""

import json

import httpx
import pytest
from typer.testing import CliRunner

from context_hub.analysis import analyze_locally
from context_hub.cli import app
from context_hub.mcp_server import register_tools
from context_hub.storage import index_repository

runner = CliRunner()
PATCH = "--- a/queue.py\n+++ b/queue.py\n@@ -1 +1 @@\n-class TaskQueue:\n+class Queue:\n"


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "queue.py").write_text("class TaskQueue:\n    pass\n", encoding="utf-8")
    index_repository(tmp_path)
    monkeypatch.chdir(tmp_path)
    # Fully configured, with one invalid setting: local commands must ignore all of it.
    monkeypatch.setenv("CONTEXT_HUB_PROVIDER", "nvidia")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvidia-test-key")
    monkeypatch.setenv("CONTEXT_HUB_RETRIES", "not-a-number")

    def refuse(*args, **kwargs):
        raise AssertionError("local command made a network request")

    monkeypatch.setattr(httpx.Client, "post", refuse)
    return tmp_path


def test_analyze_locally_reports_index_matches(project):
    result = analyze_locally("explain the task queue", project)
    assert result.likely_files == ["queue.py"]
    assert result.likely_symbols == ["TaskQueue"]
    assert result.confidence > 0

    empty = analyze_locally("zzz", project)
    assert empty.likely_files == []
    assert empty.ambiguities
    assert empty.confidence == 0


@pytest.mark.parametrize(
    "command",
    [
        ["analyze", "explain queue"],
        ["pack", "explain queue"],
        ["pack", "explain queue", "--no-llm"],
    ],
)
def test_cli_analysis_is_local_even_when_nvidia_is_configured(project, command):
    result = runner.invoke(app, command)
    assert result.exit_code == 0, result.output
    assert "queue.py" in result.stdout


def test_agent_validate_ignores_provider_settings(project):
    (project / "change.patch").write_text(PATCH, encoding="utf-8")
    result = runner.invoke(app, ["agent", "validate", "change.patch", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["status"] == "passed"


def test_mcp_packets_are_local(project):
    class Server:
        def __init__(self):
            self.tools = {}

        def tool(self):
            return lambda function: self.tools.setdefault(function.__name__, function)

    packet = register_tools(Server(), project).tools["build_context_packet"]("explain queue")
    assert packet["selected_paths"] == ["queue.py"]


def test_hosted_flag_requires_configuration(project, monkeypatch):
    monkeypatch.delenv("CONTEXT_HUB_PROVIDER")
    monkeypatch.delenv("CONTEXT_HUB_RETRIES")
    for command in ("pack", "analyze"):
        result = runner.invoke(app, [command, "explain queue", "--hosted"])
        assert result.exit_code == 1
        assert "CONTEXT_HUB_PROVIDER=nvidia" in " ".join(result.stdout.split())


def test_hosted_and_no_llm_conflict(project):
    result = runner.invoke(app, ["pack", "x", "--hosted", "--no-llm"])
    assert result.exit_code == 1
    assert "not both" in result.stdout


@pytest.mark.parametrize("command", ["pack", "analyze"])
def test_missing_index_is_actionable(tmp_path, monkeypatch, command):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, [command, "explain queue"])
    assert result.exit_code == 1
    assert "ctx index" in result.stdout
