"""The fictional corpus on disk: transcripts, the true labels beside each one, and a manifest.

Layout (under `~/GlintData/raw/calls/fictional/` by default, PLAN.md §4.3):

    manifest.json          generator version, seed, companies (with their stress quarter), call ids
    calls/<call_id>.json   the transcript, exactly the contract's `Call`
    labels/<call_id>.json  what the generator planted: counts, rates, spans, question labels

Every file is canonical JSON (sorted keys, two-space indent, trailing newline) and carries no
timestamp, so the same seed writes the same bytes. A write goes to a sibling temp folder that
replaces the old corpus in one rename.
"""

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import orjson
from pydantic import BaseModel, ConfigDict, Field

from glint.calls.model import validate_call
from glint.contracts.calls import Call
from glint.contracts.enums import AnswerLabel, CallSection
from glint.core.paths import Paths

CORPUS_DIRNAME = "fictional"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PlantedCount(_Model):
    """One lexicon in one section of one call, as planted. Counts are management words only."""

    target_per_1000: float | None = Field(
        description="The rate the generator aimed for; null where it planted by question labels"
    )
    hits: int = Field(ge=0, description="Lexicon terms planted (exactly one per sentence)")
    words: int = Field(gt=0, description="Management words in the section, after planting")


class PlantedSpan(_Model):
    segment_order: int
    start: int
    end: int
    lexicon: str


class QuestionTruth(_Model):
    question_order: int
    answer_order: int
    topic: str
    label: AnswerLabel


class CallLabels(_Model):
    call_id: str
    company_id: str
    quarter: str
    stress_call: bool = Field(description="True for the quarter the generator stressed")
    planted: dict[str, dict[CallSection, PlantedCount]]
    planted_spans: list[PlantedSpan]
    questions: list[QuestionTruth]
    fictional: Literal[True] = True


class CompanyEntry(_Model):
    id: str
    name: str
    industry: str
    stress_quarter: str | None = Field(description="Null for a control company")


class Manifest(_Model):
    generator_version: str
    seed: int
    quarters: list[str]
    companies: list[CompanyEntry]
    calls: list[str]
    note: str
    fictional: Literal[True] = True


@dataclass(frozen=True)
class Corpus:
    manifest: Manifest
    calls: dict[str, Call]
    labels: dict[str, CallLabels]

    def company_calls(self, company_id: str) -> list[Call]:
        """The company's calls, oldest first."""
        return [c for c in self.calls.values() if c.company_id == company_id]


def corpus_dir(paths: Paths | None = None) -> Path:
    return (paths or Paths.from_settings()).raw_dir / "calls" / CORPUS_DIRNAME


def dumps(model: BaseModel) -> bytes:
    data = model.model_dump(mode="json")
    return orjson.dumps(data, option=orjson.OPT_SORT_KEYS | orjson.OPT_INDENT_2) + b"\n"


def write(corpus: Corpus, out: Path) -> list[Path]:
    """Write the corpus to `out`, replacing what was there in one rename."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    (tmp / "calls").mkdir(parents=True)
    (tmp / "labels").mkdir()
    files = [("manifest.json", corpus.manifest)]
    files += [(f"calls/{cid}.json", c) for cid, c in corpus.calls.items()]
    files += [(f"labels/{cid}.json", lab) for cid, lab in corpus.labels.items()]
    for rel, model in files:
        (tmp / rel).write_bytes(dumps(model))
    old = out.with_name(out.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    if out.exists():
        out.rename(old)
    tmp.rename(out)
    if old.exists():
        shutil.rmtree(old)
    return [out / rel for rel, _ in files]


class CorpusMissingError(FileNotFoundError):
    pass


def load(folder: Path) -> Corpus:
    """Read and check a corpus. Every call passes `validate_call`, and the manifest, calls and
    labels must list the same ids."""
    manifest_path = folder / "manifest.json"
    if not manifest_path.exists():
        raise CorpusMissingError(f"no fictional calls at {folder}: run `glint calls synth`")
    manifest = Manifest.model_validate_json(manifest_path.read_bytes())
    calls: dict[str, Call] = {}
    labels: dict[str, CallLabels] = {}
    for cid in manifest.calls:
        call = validate_call(
            Call.model_validate_json((folder / "calls" / f"{cid}.json").read_bytes())
        )
        if call.id != cid:
            raise ValueError(f"{cid}.json holds call {call.id}")
        calls[cid] = call
        lab = CallLabels.model_validate_json((folder / "labels" / f"{cid}.json").read_bytes())
        if lab.call_id != cid:
            raise ValueError(f"labels/{cid}.json holds labels for {lab.call_id}")
        labels[cid] = lab
    return Corpus(manifest=manifest, calls=calls, labels=labels)
