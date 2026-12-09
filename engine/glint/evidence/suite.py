"""The recording suite the guidance-label replay tests use.

Record with `glint llm record glint.evidence.suite:run`.

One labelling call per 8-K fixture with a press release (engine/tests/fixtures/sec-text), made
exactly as `glint evidence` makes it (`service.label_press_release`). Company names are SEC's, as
`resolve_company` gives them, so a replay of `build_report` meets the same recording.
"""

import tempfile
from pathlib import Path
from typing import Any

from glint.evidence.config import load_config
from glint.evidence.fetch import press_release
from glint.evidence.service import label_press_release
from glint.filingtext.fetch import FetchedFiling
from glint.fixtures.sec_text import FIXTURE_DIR, materialize
from glint.llm.client import Completion, Gateway

# Fixture folder → the company name in SEC's ticker file.
RELEASES: dict[str, str] = {
    "ADBE-8-K-2026-06": "ADOBE INC.",
    "ADBE-8-K-7.01": "ADOBE INC.",
    "ADBE-8-K-2026-09": "ADOBE INC.",
    "AAPL-8-K-2026-07": "Apple Inc.",
    "AAPL-8-K-2026-11": "Apple Inc.",
    "LOW-8-K": "LOWES COMPANIES INC",
    "NVDA-8-K": "NVIDIA CORP",
}


def run(gateway: Gateway, run_id: str) -> list[Completion[Any]]:
    cfg = load_config()
    out: list[Completion[Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, company in RELEASES.items():
            fetched = FetchedFiling.from_folder(materialize(FIXTURE_DIR / name, Path(tmp)))
            release = press_release(fetched, cfg)
            _, completion = label_press_release(
                gateway,
                release,
                company=company,
                form=fetched.filing.form,
                accession=fetched.filing.accession,
                cfg=cfg,
                run_id=run_id,
            )
            out.append(completion)
    return out
