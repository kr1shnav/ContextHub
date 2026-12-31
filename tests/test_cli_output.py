"""CLI behavior when output is redirected and when inputs are unusual."""

import json
import os
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from context_hub.cli import app
from context_hub.storage import index_repository

runner = CliRunner()


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "queue.py").write_text(
        "class TaskQueue:\n    label = '\u2192 [red]task[/red] " + "x" * 200 + "'\n",
        encoding="utf-8",
    )
    (tmp_path / "worker.py").write_text("import queue\n", encoding="utf-8")
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "[id].py").write_text("def queue_page():\n    pass\n", encoding="utf-8")
    index_repository(tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize(
    "command",
    [
        ["scan"],
        ["deps", "worker.py"],
        ["dependents", "queue.py"],
        ["search", "queue"],
        ["pack", "queue", "--no-llm", "--json"],
    ],
)
def test_redirected_output_survives_a_legacy_code_page(project, command):
    result = subprocess.run(
        [sys.executable, "-m", "context_hub.cli", *command],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"},
    )
    assert result.returncode == 0, result.stderr
    if "--json" in command:
        assert json.loads(result.stdout)["files"]


def test_pack_json_preserves_file_content(project):
    result = runner.invoke(app, ["pack", "queue", "--no-llm", "--json"])
    files = {item["path"]: item["content"] for item in json.loads(result.stdout)["files"]}
    assert files["queue.py"] == (project / "queue.py").read_text(encoding="utf-8")


def test_bracketed_paths_are_printed_verbatim(project):
    assert "pages/[id].py" in runner.invoke(app, ["search", "queue page"]).stdout
    assert "pages/[id].py" in runner.invoke(app, ["inspect", "pages/[id].py"]).stdout


def test_search_path_filter_applies_before_limit(project):
    result = runner.invoke(app, ["search", "queue", "--path", "pages", "--limit", "1"])
    assert "pages/[id].py" in result.stdout


@pytest.mark.parametrize("command", ["scan", "index", "graph"])
def test_missing_directory_is_rejected_and_not_created(tmp_path, command):
    missing = tmp_path / "missing"
    result = runner.invoke(app, [command, str(missing)])
    assert result.exit_code == 2
    assert not missing.exists()
