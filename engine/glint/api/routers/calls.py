"""`/api/calls…` (WT-28): fictional calls and their stress reads. Fiction only (PLAN.md §4.6):

- every call and read carries `fictional: true`, and ids look like `fict-03-2026q3`;
- there is no route keyed by ticker or CIK, and an id that isn't fictional is a 404 saying real
  companies have no transcript source yet, so a real company page can never get a transcript;
- reads are computed from the transcript on request (deterministic, no writes) and stay
  invisible to agents (`agent_visible: false`, D9). The question labels and non-answer rate come
  from labels `glint calls eval` saved for that exact transcript (WT-30); a read never calls a
  model, and without saved labels the rate is null.

The corpus is what `glint calls synth` wrote under `GLINT_RAW_DIR/calls/fictional/`. Without one,
the list is empty and single calls are 404s that say how to make it.
"""

from fastapi import APIRouter, Request

from glint.api.build import BuildManager
from glint.api.deps import Builds, response_build_id
from glint.api.errors import ApiError
from glint.calls import corpus as corpus_io
from glint.calls.classifier import classified_dir, load_classification
from glint.calls.corpus import Corpus
from glint.calls.features import Detector
from glint.calls.model import CallModelError, parse_call_id, summary
from glint.calls.read import CorpusCache, CorpusUnreadableError, default_detector, stress_read
from glint.contracts.api import ErrorCode
from glint.contracts.calls import (
    Call,
    CallListResponse,
    CallResponse,
    StressResponse,
)

router = APIRouter(tags=["calls"])

NO_REAL_TRANSCRIPTS = (
    "No transcript source yet: Glint has only fictional calls (ids like fict-03-2026q3), and "
    "real companies have none"
)
NO_CORPUS = "No fictional calls yet: run `glint calls synth`"
CORPUS_UNREADABLE = "The fictional calls can't be read right now; run `glint calls synth` again"

_cache = CorpusCache()
_detector: Detector | None = None


def _corpus(manager: BuildManager) -> Corpus | None:
    try:
        return _cache.get(corpus_io.corpus_dir(manager.paths))
    except CorpusUnreadableError as exc:
        raise ApiError(503, ErrorCode.INTERNAL, f"{CORPUS_UNREADABLE}: {exc}") from exc


def _detector_once() -> Detector:
    global _detector  # noqa: PLW0603 (config is read once per process, like the registry)
    if _detector is None:
        _detector = default_detector()
    return _detector


def _call_or_404(manager: BuildManager, call_id: str) -> tuple[Corpus, Call]:
    try:
        parse_call_id(call_id)
    except CallModelError:
        raise ApiError(404, ErrorCode.NOT_FOUND, NO_REAL_TRANSCRIPTS) from None
    corpus = _corpus(manager)
    if corpus is None:
        raise ApiError(404, ErrorCode.NOT_FOUND, NO_CORPUS)
    call = corpus.calls.get(call_id)
    if call is None:
        raise ApiError(404, ErrorCode.NOT_FOUND, f"No fictional call {call_id}")
    return corpus, call


@router.get("/api/calls")
def list_calls(request: Request, manager: Builds) -> CallListResponse:
    """Every fictional call, by company then quarter."""
    corpus = _corpus(manager)
    calls = [] if corpus is None else [summary(c) for c in corpus.calls.values()]
    return CallListResponse(build_id=response_build_id(request), calls=calls)


@router.get("/api/calls/{call_id}")
def get_call(request: Request, manager: Builds, call_id: str) -> CallResponse:
    """One fictional transcript: participants, prepared remarks and Q&A turns."""
    _, call = _call_or_404(manager, call_id)
    return CallResponse(build_id=response_build_id(request), call=call)


@router.get("/api/calls/{call_id}/stress")
def get_stress(request: Request, manager: Builds, call_id: str) -> StressResponse:
    """The call's stress read against the company's own earlier calls."""
    corpus, call = _call_or_404(manager, call_id)
    classified = load_classification(classified_dir(corpus_io.corpus_dir(manager.paths)), call)
    read = stress_read(call, corpus.company_calls(call.company_id), _detector_once(), classified)
    return StressResponse(build_id=response_build_id(request), read=read)
