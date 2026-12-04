"""Prompts are files: Markdown with YAML front matter that names and versions them (PLAN.md §4.5).

    ---
    name: research_narrative
    version: "3"
    description: One section of a research report, on the research surface.
    ---
    You are writing one section of …

The version goes into every cache key and every `llm_calls` row, so a changed prompt never reuses
an answer written for the old one. Bump it whenever the text changes; a test checks that every
prompt in the repo has one. Each worktree keeps its prompts beside its code (`research/prompts/`,
`agents/prompts/`) and loads them with `load_prompt`.

`load_prompt` appends Glint's grounding rules (`_rules.md`, versioned the same way) unless told
not to, and the rules' version becomes part of the prompt's: `3+rules.1`. The model is told the
rules the answer will be checked against.
"""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import cast

import yaml

from glint.core.errors import GlintError

PROMPTS_DIR = Path(__file__).parent
RULES_PATH = PROMPTS_DIR / "_rules.md"

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.DOTALL)
_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_VERSION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.\-]*$")


class PromptError(GlintError):
    code = "PROMPT"


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    system: str


@dataclass(frozen=True)
class PromptFile:
    name: str
    version: str
    description: str
    body: str


def read_prompt_file(path: Path) -> PromptFile:
    m = _FRONT_MATTER.match(path.read_text(encoding="utf-8"))
    if m is None:
        raise PromptError(f"{path}: no YAML front matter (--- … ---) at the top")
    loaded: object = yaml.safe_load(m.group(1))
    if not isinstance(loaded, dict):
        raise PromptError(f"{path}: front matter must be a mapping")
    meta = cast(dict[str, object], loaded)
    name, version = meta.get("name"), meta.get("version")
    if not isinstance(name, str) or not _NAME.match(name):
        raise PromptError(f"{path}: `name` must be snake_case, got {name!r}")
    # A bare `version: 3` in YAML is an int; a version is text, so `"3"` and `3` both mean "3".
    if isinstance(version, int) and not isinstance(version, bool):
        version = str(version)
    if not isinstance(version, str) or not _VERSION.match(version):
        raise PromptError(f'{path}: `version` is required (e.g. "1"), got {version!r}')
    unknown = set(meta) - {"name", "version", "description"}
    if unknown:
        raise PromptError(f"{path}: unknown front matter keys {sorted(unknown)}")
    body = m.group(2).strip()
    if not body:
        raise PromptError(f"{path}: empty prompt")
    return PromptFile(name, version, str(meta.get("description", "")), body)


@cache
def _rules() -> PromptFile:
    return read_prompt_file(RULES_PATH)


def load_prompt(path: Path, *, with_rules: bool = True) -> Prompt:
    f = read_prompt_file(path)
    if not with_rules:
        return Prompt(f.name, f.version, f.body)
    rules = _rules()
    return Prompt(
        name=f.name,
        version=f"{f.version}+rules.{rules.version}",
        system=f"{f.body}\n\n{rules.body}",
    )
