"""The answer cache: grounded answers as JSON files in `GLINT_LLM_CACHE_DIR` (PLAN.md §4.3).

Same model, same prompt (name, version and exact text), same schema, same inputs: same answer,
for $0. The key is a SHA-256 over those parts as sorted-key JSON, so any change misses, and a
changed prompt never reuses an answer written for the old one. Files are written atomically (a
reader sees the old file or the new one), one per key, under a two-character fan-out folder.

Only grounded answers are stored. On a hit the gateway checks the answer again against today's
rules and index before using it, so a cached answer can't outlive a ticker or a verdict phrase.
The folder is safe to delete; refilling it costs money.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from glint.llm.prompts import Prompt
from glint.llm.store import write_json_atomic
from glint.llm.transport import canonical

CACHE_FORMAT = 1


def cache_key(
    *,
    model: str,
    prompt: Prompt,
    schema: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: Mapping[str, Any] | None,
) -> str:
    parts = {
        "format": CACHE_FORMAT,
        "model": model,
        "prompt": {
            "name": prompt.name,
            "version": prompt.version,
            "system_sha256": hashlib.sha256(prompt.system.encode()).hexdigest(),
        },
        "schema": schema,
        "inputs": inputs,
        "context": context,
    }
    return hashlib.sha256(canonical(parts).encode()).hexdigest()


@dataclass(frozen=True)
class CachedAnswer:
    answer_json: str
    attempts: int  # how many attempts the original call needed
    created_at: str


class AnswerCache:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def path(self, key: str) -> Path:
        return self.folder / key[:2] / f"{key}.json"

    def get(self, key: str) -> CachedAnswer | None:
        path = self.path(key)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return None  # unreadable or corrupt: a miss; the next answer overwrites it
        if data.get("format") != CACHE_FORMAT:
            return None
        return CachedAnswer(data["answer"], int(data["attempts"]), data["created_at"])

    def put(
        self,
        key: str,
        *,
        answer_json: str,
        attempts: int,
        model: str,
        prompt: Prompt,
        created_at: datetime,
    ) -> None:
        write_json_atomic(
            self.path(key),
            {
                "format": CACHE_FORMAT,
                "model": model,
                "prompt_name": prompt.name,
                "prompt_version": prompt.version,
                "attempts": attempts,
                "answer": answer_json,
                "created_at": created_at.isoformat(timespec="seconds"),
            },
        )
