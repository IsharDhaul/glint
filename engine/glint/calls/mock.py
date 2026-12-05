"""Mock-mode bodies for `/api/calls…` (WT-28): `web/mocks/calls*.json`.

`glint fixtures synthetic` calls `export_mocks` after the fund mocks. It generates the corpus for
`MOCK_SEED` in memory (nothing under the raw dir changes) and writes what the API would answer:

- `calls.json`: `GET /api/calls` (all 96 summaries);
- `calls_detail.json`: `{call_id: GET /api/calls/{id}}` for `MOCK_COMPANIES`;
- `calls_stress.json`: `{call_id: GET /api/calls/{id}/stress}` for the same calls.

Two companies keep the files small: one with a stressed quarter (it ends on the stress) and one
control, eight calls each, so the reader can show a read against a full history. WT-31 adds the
MSW handlers. Every body says `fictional: true`.
"""

from pathlib import Path
from typing import Any

import orjson

from glint.calls.generator import generate
from glint.calls.model import summary
from glint.calls.read import default_detector, stress_read
from glint.contracts.calls import CallListResponse, CallResponse, StressResponse

MOCK_SEED = 7
MOCK_COMPANIES = ("fict-02", "fict-03")  # seed 7: fict-02 stressed in 2026Q3, fict-03 a control
MOCK_FILES = ("calls.json", "calls_detail.json", "calls_stress.json")


def _dump(path: Path, data: Any) -> None:
    path.write_bytes(orjson.dumps(data, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n")


def export_mocks(out: Path, build_id: str) -> list[Path]:
    corpus = generate(MOCK_SEED)
    detector = default_detector()
    out.mkdir(parents=True, exist_ok=True)
    listing = CallListResponse(build_id=build_id, calls=[summary(c) for c in corpus.calls.values()])
    detail: dict[str, Any] = {}
    stress: dict[str, Any] = {}
    for company in MOCK_COMPANIES:
        calls = corpus.company_calls(company)
        for call in calls:
            detail[call.id] = CallResponse(build_id=build_id, call=call).model_dump(mode="json")
            read = stress_read(call, calls, detector)
            stress[call.id] = StressResponse(build_id=build_id, read=read).model_dump(mode="json")
    paths = [out / name for name in MOCK_FILES]
    _dump(paths[0], listing.model_dump(mode="json"))
    _dump(paths[1], detail)
    _dump(paths[2], stress)
    return paths
