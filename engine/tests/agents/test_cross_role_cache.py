"""Cross-role prompt caching (WT-54 step 4): every request in one debate shares its prefix up to
the cache breakpoint, whichever role it is for. Planted answers; never the network."""

import json

from glint.agents.debate import start_and_run
from glint.contracts.enums import AgentRole
from glint.contracts.room import ProposalRequest
from tests.agents.conftest import Setup, happy


def test_every_turn_of_a_debate_shares_the_cached_prefix(setup: Setup) -> None:
    s = setup
    happy(s)
    start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    sent = s.transport.sent
    assert s.transport.roles_sent() == [AgentRole.ANALYST, AgentRole.RISK, AgentRole.ANALYST,
                                        AgentRole.PM]  # fmt: skip

    def prefix(request: dict[str, object]) -> str:
        """What the cache keys on, up to and including the breakpoint: the system prompt, the
        answer format and the first user block (the digest, marked for caching)."""
        first = request["messages"][0]["content"][0]  # type: ignore[index]
        assert first["cache_control"] == {"type": "ephemeral"}  # type: ignore[index]
        return json.dumps([request["system"], request["output_config"], first], sort_keys=True)

    assert len({prefix(r) for r in sent}) == 1
    # What differs between roles comes after the breakpoint: the inputs, which name the role.
    assert len({json.dumps(r["messages"], sort_keys=True) for r in sent}) == len(sent)
