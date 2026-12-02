"""One gateway per source (PLAN.md §4.5): only `glint/llm/` may import the Anthropic SDK."""

import ast
from pathlib import Path

import glint

PACKAGE = Path(glint.__file__).parent
GATEWAY = PACKAGE / "llm"


def _imports_anthropic(path: Path) -> bool:
    tree = ast.parse(path.read_text(), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(
            a.name.split(".")[0] == "anthropic" for a in node.names
        ):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "anthropic":
            return True
    return False


def test_only_the_llm_gateway_imports_anthropic() -> None:
    offenders = [
        str(p.relative_to(PACKAGE))
        for p in PACKAGE.rglob("*.py")
        if GATEWAY not in p.parents and _imports_anthropic(p)
    ]
    assert offenders == []
