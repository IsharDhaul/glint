"""Prompts are versioned files; the rules' version is part of every prompt's."""

from pathlib import Path

import pytest

import glint
from glint.llm.prompts import PROMPTS_DIR, PromptError, load_prompt, read_prompt_file

PACKAGE = Path(glint.__file__).parent


def test_gateway_prompt_carries_the_rules_and_both_versions() -> None:
    p = load_prompt(PROMPTS_DIR / "gateway_check.md")
    assert p.name == "gateway_check"
    assert p.version == "1+rules.1"
    assert p.system.startswith("You are checking")
    assert "How Glint checks your answer" in p.system

    bare = load_prompt(PROMPTS_DIR / "gateway_check.md", with_rules=False)
    assert bare.version == "1" and "How Glint checks" not in bare.system


def test_every_prompt_in_the_package_has_a_name_and_version() -> None:
    files = sorted(PACKAGE.rglob("prompts/*.md"))
    assert files, "expected at least the gateway's own prompts"
    names = [read_prompt_file(f).name for f in files]  # raises on a missing version
    assert len(names) == len(set(names)), f"duplicate prompt names: {names}"


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("no front matter", "no YAML front matter"),
        ("---\nname: x\n---\nbody\n", "`version` is required"),
        ("---\nname: X-y\nversion: '1'\n---\nbody\n", "snake_case"),
        ("---\nname: x\nversion: '1'\nmodel: opus\n---\nbody\n", "unknown front matter"),
        ("---\nname: x\nversion: '1'\n---\n\n", "empty prompt"),
    ],
)
def test_bad_prompt_files_are_rejected(tmp_path: Path, text: str, error: str) -> None:
    path = tmp_path / "p.md"
    path.write_text(text)
    with pytest.raises(PromptError, match=error):
        read_prompt_file(path)


def test_a_numeric_version_is_text(tmp_path: Path) -> None:
    path = tmp_path / "p.md"
    path.write_text("---\nname: x\nversion: 3\n---\nWrite.\n")
    assert read_prompt_file(path).version == "3"
