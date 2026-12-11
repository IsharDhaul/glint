"""Nebula's chat (docs/nebula/CHAT.md): the tools, the brief, the loop and the store. WT-71."""

from typing import Any


def chat_suite(gateway: Any, run_id: str) -> Any:
    """Nebula's recording suite, under the name its recordings folder needs.

    `glint llm record glint.nebula:chat_suite` saves into `tests/fixtures/llm/nebula_chat_suite`:
    `resolve_suite` names the folder from the module and the function. See `glint.nebula.suite`.
    """
    from glint.nebula import suite  # noqa: PLC0415 (the package stays light to import)

    return suite.run(gateway, run_id)
