"""A stress read (WT-28 step 5): the features of one call against the company's own history, with
evidence spans and the detector version. A reading aid only: `agent_visible` is false and stays
false until a study on real transcripts says the score predicts something (PLAN.md D9).

The read is computed fresh from the transcript; it is deterministic, so the API serves it without
storing anything. `glint calls read` also saves it to `stress_reads` in `user.sqlite`, where the
schema refuses a fictional read that carries a CIK (PLAN.md §4.6).
"""

import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path

import orjson

from glint.calls import corpus as corpus_io
from glint.calls.classifier import SavedClassification, non_answer_note
from glint.calls.corpus import Corpus
from glint.calls.features import TONE_NET, Detector, features_for
from glint.calls.model import is_fictional_id
from glint.contracts.calls import Call, StressRead
from glint.contracts.config import load_lexicons, load_stress
from glint.user.db import new_id, now_utc


def default_detector() -> Detector:
    return Detector(load_stress(), load_lexicons())


def stress_read(
    call: Call,
    company_calls: Sequence[Call],
    detector: Detector,
    classified: SavedClassification | None = None,
) -> StressRead:
    """`classified`: the call's saved question labels (WT-30), which bring the questions and the
    non-answer rate; without them both stay empty and null. Never calls a model."""
    if classified is not None and classified.call_id != call.id:
        raise ValueError(f"labels for {classified.call_id} passed to the read of {call.id}")
    feats, measures, history = features_for(call, company_calls, detector)
    shown = set(detector.features)
    if TONE_NET in shown:
        shown |= {"positive", "negative"}
    return StressRead(
        call_id=call.id,
        detector_version=detector.version,
        features=feats,
        evidence=[e for e in measures.evidence if e.feature in shown],
        questions=list(classified.questions) if classified else [],
        non_answer_rate=classified.non_answer_rate if classified else None,
        non_answer_note=non_answer_note(
            classified.questions if classified else None,
            classified.question_count if classified else 0,
        ),
        history_calls=history,
    )


class FictionalReadError(ValueError):
    pass


def save_read(con: sqlite3.Connection, owner_id: str, read: StressRead) -> str:
    """Store a read. Every read today is about a fictional call: fictional = 1 and no CIK, ever.
    There is deliberately no way to pass a CIK."""
    if not is_fictional_id(read.call_id) or read.fictional is not True:
        raise FictionalReadError(f"only fictional calls have stress reads: {read.call_id!r}")
    rid = new_id()
    con.execute(
        "INSERT INTO stress_reads (id, owner_id, call_id, cik, fictional, detector_version,"
        " features_json, evidence_json, created_at) VALUES (?, ?, ?, NULL, 1, ?, ?, ?, ?)",
        [
            rid,
            owner_id,
            read.call_id,
            read.detector_version,
            orjson.dumps([f.model_dump(mode="json") for f in read.features]).decode(),
            orjson.dumps([e.model_dump(mode="json") for e in read.evidence]).decode(),
            now_utc(),
        ],
    )
    con.commit()
    return rid


class CorpusUnreadableError(RuntimeError):
    """The corpus exists but can't be read (being rewritten by `glint calls synth`, or damaged)."""


class CorpusCache:
    """The corpus on disk, re-read when its manifest changes (a new `glint calls synth`)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: tuple[str, int] | None = None
        self._corpus: Corpus | None = None

    def get(self, folder: Path) -> Corpus | None:
        """The corpus, or None if nothing has been generated there."""
        manifest = folder / "manifest.json"
        try:
            key = (str(folder), manifest.stat().st_mtime_ns)
        except FileNotFoundError:
            return None
        with self._lock:
            if self._key != key or self._corpus is None:
                try:
                    fresh = corpus_io.load(folder)
                except (OSError, ValueError) as exc:  # mid-rewrite or damaged
                    if self._corpus is not None and self._key and self._key[0] == key[0]:
                        return self._corpus  # this folder's last good corpus; retried next time
                    raise CorpusUnreadableError(str(exc)) from exc
                self._corpus, self._key = fresh, key
            return self._corpus
