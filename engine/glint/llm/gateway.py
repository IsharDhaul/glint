"""Opening the gateway: the transport for `GLINT_LLM_MODE`, the user database, the answer cache.

    gateway = open_gateway()                       # live: a key, or the plain view without one
    gateway = open_gateway(settings, suite="gateway")  # replay in tests, from recordings

Modes (PLAN.md §4.5, the brief's step 8):

- **live** — the Anthropic API through the SDK. Without `ANTHROPIC_API_KEY` there's no transport,
  and every call is the plain view with reason `no_api_key` (Glint runs without a key).
- **record** — live, and each answer saved to `engine/tests/fixtures/llm/<suite>/` under the hash
  of its request. Manual only: `glint llm record <suite>` (costs money).
- **replay** — answers only from those recordings; a missing recording raises. The test default:
  under pytest, opening the gateway in any other mode is an error, so no test can reach the API.
"""

import os
from pathlib import Path

from glint.contracts.enums import LlmMode
from glint.core.paths import Paths
from glint.core.settings import Settings, get_settings
from glint.llm.batch import BatchTransport
from glint.llm.cache import AnswerCache
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.transport import (
    AnthropicBatchTransport,
    AnthropicTransport,
    FillMissingTransport,
    LlmError,
    RecordingBatchTransport,
    RecordingTransport,
    ReplayBatchTransport,
    ReplayTransport,
    Transport,
)
from glint.user.db import UserDatabase

RECORDINGS_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "llm"
"""Recordings, one folder per suite. Committed: they are what tests replay."""


def recordings_dir(suite: str) -> Path:
    if not suite.replace("_", "").replace("-", "").isalnum():
        raise LlmError(f"suite name {suite!r}: letters, digits, '-' and '_' only")
    return RECORDINGS_DIR / suite


def under_pytest() -> bool:
    return "PYTEST_CURRENT_TEST" in os.environ


def make_transport(
    cfg: GatewayConfig, suite: str | None, *, missing_only: bool = False
) -> Transport | None:
    """The transport for the configured mode. None: no model is reachable (live, no key).

    `missing_only` (record mode): replay what is recorded and send only the rest.
    """
    if under_pytest() and cfg.mode is not LlmMode.REPLAY:
        raise LlmError("tests replay recordings: open the gateway with GLINT_LLM_MODE=replay")
    if cfg.mode is LlmMode.REPLAY:
        if suite is None:
            raise LlmError("replay mode needs a suite of recordings")
        return ReplayTransport(recordings_dir(suite))
    live = AnthropicTransport(cfg.api_key) if cfg.api_key else None
    if cfg.mode is LlmMode.RECORD:
        if live is None:
            raise LlmError("record mode calls the API: set ANTHROPIC_API_KEY")
        if suite is None:
            raise LlmError("record mode needs a suite to save recordings into")
        if missing_only:
            return FillMissingTransport(live, recordings_dir(suite))
        return RecordingTransport(live, recordings_dir(suite))
    return live


def make_batch_transport(cfg: GatewayConfig, suite: str | None) -> BatchTransport | None:
    """The Message Batches transport for the configured mode (WT-68), the same rules as
    `make_transport`: replay from recordings under pytest, live with a key, recorded on request.
    None: no model is reachable (live, no key), so nothing batches."""
    if under_pytest() and cfg.mode is not LlmMode.REPLAY:
        raise LlmError("tests replay recordings: open the gateway with GLINT_LLM_MODE=replay")
    if cfg.mode is LlmMode.REPLAY:
        if suite is None:
            raise LlmError("replay mode needs a suite of recordings")
        return ReplayBatchTransport(recordings_dir(suite))
    live = AnthropicBatchTransport(cfg.api_key) if cfg.api_key else None
    if cfg.mode is LlmMode.RECORD:
        if live is None:
            raise LlmError("record mode calls the API: set ANTHROPIC_API_KEY")
        if suite is None:
            raise LlmError("record mode needs a suite to save recordings into")
        return RecordingBatchTransport(live, recordings_dir(suite))
    return live


def open_gateway(
    settings: Settings | None = None,
    *,
    suite: str | None = None,
    user_db: UserDatabase | None = None,
    cfg: GatewayConfig | None = None,
    missing_only: bool = False,
) -> Gateway:
    s = settings or get_settings()
    resolved = cfg or GatewayConfig.resolve(s)
    return Gateway(
        resolved,
        make_transport(resolved, suite, missing_only=missing_only),
        user_db or UserDatabase(Paths.from_settings(s).user_db),
        cache=AnswerCache(resolved.cache_dir),
    )
