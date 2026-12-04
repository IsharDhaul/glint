"""Prompts: a name, a version, and the system text the model reads."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    system: str
