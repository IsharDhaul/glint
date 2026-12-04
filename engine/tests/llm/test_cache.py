"""The answer cache: a hit costs $0 and still writes its one row; only grounded answers are kept."""

import json
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from glint.contracts.enums import LlmMode, LlmSurface, ModelRole
from glint.llm.cache import AnswerCache, cache_key
from glint.llm.client import Completion, Gateway
from glint.llm.config import GatewayConfig
from glint.llm.metering import read_calls
from glint.llm.prompts import Prompt
from glint.llm.transport import RawResponse, ReplayTransport, Request, output_schema
from glint.user.db import UserDatabase
from tests.llm.conftest import NOW, PROMPT, PURPOSE, Note, Planter

INPUTS = {"company": "Example Corp", "revenue": "$1.24B"}
GOOD = json.dumps({"note": "Revenue was $1.24B.", "conviction": 0.5})


class Spy:
    def __init__(self, inner: ReplayTransport) -> None:
        self.inner = inner
        self.sent = 0

    def send(self, request: Request) -> RawResponse:
        self.sent += 1
        return self.inner.send(request)


@pytest.fixture
def spy(recordings: Path) -> Spy:
    return Spy(ReplayTransport(recordings))


@pytest.fixture
def cache(cfg: GatewayConfig) -> AnswerCache:
    return AnswerCache(cfg.cache_dir)


def make(cfg: GatewayConfig, spy: Spy | None, db: UserDatabase, cache: AnswerCache) -> Gateway:
    return Gateway(cfg, spy, db, cache=cache, clock=lambda: NOW)


def ask(
    gateway: Gateway, prompt: Prompt = PROMPT, surface: LlmSurface = LlmSurface.FUND
) -> Completion[Note]:
    return gateway.complete(
        purpose=PURPOSE,
        prompt=prompt,
        inputs=INPUTS,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=surface,
    )


def test_a_hit_costs_nothing_and_writes_one_row(
    cfg: GatewayConfig, spy: Spy, user_db: UserDatabase, cache: AnswerCache, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    gateway = make(cfg, spy, user_db, cache)
    first, second = ask(gateway), ask(gateway)
    assert spy.sent == 1
    assert first.cost_usd > 0 and not first.cache_hit
    assert second.cache_hit and second.cost_usd == 0 and second.answer == first.answer
    assert second.grounding is not None and second.grounding.passed
    with closing(user_db.connect()) as con:
        rows = read_calls(con, user_db.ensure().id)
    assert [(r.cache_hit, r.cost_usd == 0, r.attempts) for r in rows] == [
        (False, False, 1),
        (True, True, 0),
    ]
    assert rows[1].id == second.call_id and rows[1].grounded is True


def test_the_cache_answers_even_without_a_key(
    cfg: GatewayConfig, spy: Spy, user_db: UserDatabase, cache: AnswerCache, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    ask(make(cfg, spy, user_db, cache))
    assert ask(make(cfg, None, user_db, cache)).cache_hit


def test_a_new_prompt_version_misses(
    cfg: GatewayConfig, spy: Spy, user_db: UserDatabase, cache: AnswerCache, plant: Planter
) -> None:
    v2 = replace(PROMPT, version="2")
    plant(GOOD, inputs=INPUTS)
    plant(GOOD, inputs=INPUTS, prompt=v2)
    gateway = make(cfg, spy, user_db, cache)
    ask(gateway)
    assert not ask(gateway, prompt=v2).cache_hit and spy.sent == 2


def test_fallbacks_are_not_cached(
    cfg: GatewayConfig, spy: Spy, user_db: UserDatabase, cache: AnswerCache, plant: Planter
) -> None:
    bad = '{"note": "no conviction"}'
    why = "- the answer doesn't match the schema at conviction: Field required"
    plant(bad, inputs=INPUTS)
    plant(bad, inputs=INPUTS, retry_of=(bad, why))
    gateway = make(cfg, spy, user_db, cache)
    ask(gateway)
    ask(gateway)
    assert spy.sent == 4
    assert not any(cache.folder.rglob("*.json"))


def test_a_cached_answer_is_checked_again(
    cfg: GatewayConfig, spy: Spy, user_db: UserDatabase, cache: AnswerCache, plant: Planter
) -> None:
    """Cached on the fund surface, asked on research where its verdict isn't allowed: a miss."""
    verdict = json.dumps({"note": "Looks undervalued.", "conviction": 0.5})
    why = '- verdict phrase "undervalued" in note: research describes and asks, it doesn\'t judge'
    plant(verdict, inputs=INPUTS)
    plant(verdict, inputs=INPUTS, retry_of=(verdict, why))
    gateway = make(cfg, spy, user_db, cache)
    assert ask(gateway).ok
    research = ask(gateway, surface=LlmSurface.RESEARCH)
    assert not research.cache_hit and research.answer is None and spy.sent == 3


def test_record_mode_never_reads_the_cache(
    cfg: GatewayConfig, spy: Spy, user_db: UserDatabase, cache: AnswerCache, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    ask(make(cfg, spy, user_db, cache))
    recording = replace(cfg, mode=LlmMode.RECORD)
    assert not ask(make(recording, spy, user_db, cache)).cache_hit and spy.sent == 2


def test_files_are_written_whole_and_corrupt_ones_miss(
    cfg: GatewayConfig, spy: Spy, user_db: UserDatabase, cache: AnswerCache, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    ask(make(cfg, spy, user_db, cache))
    [path] = list(cache.folder.rglob("*.json"))
    assert not list(cache.folder.rglob("*.tmp"))
    stored = json.loads(path.read_text())
    assert stored["prompt_version"] == "1" and stored["model"] == "claude-sonnet-5-5"
    path.write_text("{ half a file")
    assert not ask(make(cfg, spy, user_db, cache)).cache_hit


def test_the_key_covers_model_prompt_text_schema_and_inputs() -> None:
    schema = output_schema(Note)
    base = {"model": "m", "prompt": PROMPT, "schema": schema, "inputs": {"a": 1}, "context": None}
    k = cache_key(**base)  # type: ignore[arg-type]
    assert k == cache_key(**{**base, "inputs": {"a": 1}})  # type: ignore[arg-type]
    for change in (
        {"model": "m2"},
        {"prompt": replace(PROMPT, version="2")},
        {"prompt": replace(PROMPT, system=PROMPT.system + " ")},
        {"inputs": {"a": 2}},
        {"context": {"digest": "x"}},
        {"schema": {**schema, "title": "Other"}},
    ):
        assert cache_key(**{**base, **change}) != k, change  # type: ignore[arg-type]
