import re
from pathlib import Path

import typer

from context_hub.cli import app

ROOT = Path(__file__).parents[1]


def test_readme_links_point_to_checked_in_guides():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\((docs/[^)]+)\)", readme)
    assert links
    assert all((ROOT / link).is_file() for link in links)


def test_documented_quickstart_uses_registered_commands():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for command in ("ctx init .", "ctx index .", "ctx search", "ctx inspect", "ctx pack"):
        assert command in readme
    assert "--no-llm" in readme


def test_documentation_does_not_contain_merge_markers_or_api_key_values():
    for path in [ROOT / "README.md", *((ROOT / "docs").glob("*.md"))]:
        text = path.read_text(encoding="utf-8")
        assert "<<<<<<<" not in text
        assert "=======" not in text
        assert ">>>>>>>" not in text
        assert "test-key" not in text


def _commands(command, prefix="ctx"):
    children = getattr(command, "commands", None)
    if not children:
        yield prefix, command
        return
    for name, child in children.items():
        yield from _commands(child, f"{prefix} {name}")


def test_readme_documents_exactly_the_registered_commands_and_their_options():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    reference = readme.split("## CLI reference")[1].split("## Common workflows")[0]
    sections = {
        part.split("`", 1)[0]: part for part in re.split(r"^#### `", reference, flags=re.M)[1:]
    }
    commands = dict(_commands(typer.main.get_command(app)))
    assert set(sections) == set(commands)
    for name, command in commands.items():
        for label in ("Purpose", "Syntax", "Example", "Expected result"):
            assert f"**{label}:**" in sections[name], f"{name}: {label}"
        for parameter in command.params:
            for option in parameter.opts:
                if option.startswith("--"):
                    assert option in sections[name], f"{name}: {option}"


def test_readme_internal_anchors_exist():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    headings = re.findall(r"^#+ (.+)$", readme, flags=re.M)
    anchors = {re.sub(r"[^\w\- ]", "", h).strip().lower().replace(" ", "-") for h in headings}
    assert set(re.findall(r"\]\(#([^)]+)\)", readme)) <= anchors
