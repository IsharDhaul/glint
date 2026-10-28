"""Shared fixtures. Tests never touch the network or real data directories."""

import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from glint.core.settings import Settings


def make_settings(**fields: object) -> Settings:
    """Build Settings from explicit fields only: no environment, no `.env`."""
    return Settings.model_validate(fields)


class NetworkBlockedError(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def _block_network(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Any socket connection outside `@pytest.mark.live` tests fails loudly."""
    if request.node.get_closest_marker("live") is None:

        def guard(*_args: object, **_kwargs: object) -> None:
            raise NetworkBlockedError("network access in a non-live test")

        monkeypatch.setattr(socket.socket, "connect", guard)
        monkeypatch.setattr(socket.socket, "connect_ex", guard)
        monkeypatch.setattr(socket, "create_connection", guard)
    yield


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings isolated from `.env` and the real data dirs."""
    return make_settings(
        sec_user_agent="Glint tests glint-tests@example.org",
        raw_dir=tmp_path / "raw",
        db_dir=tmp_path / "data",
    )
