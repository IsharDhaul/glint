"""WT-49: the Lab's recorded written report replays from the committed recordings, the same
every time, grounded, with its metered cost."""

from pathlib import Path

from glint.contracts.enums import ReportMode
from glint.contracts.llm import UsageResponse
from glint.contracts.research import ResearchResponse
from glint.research import lab_mock
from glint.research.narrative import SECTIONS


def test_the_recorded_report_is_written_grounded_and_costed(tmp_path: Path) -> None:
    body = lab_mock.responses(tmp_path / "a")
    assert lab_mock.responses(tmp_path / "b") == body, "regenerates the same"
    report = ResearchResponse.model_validate(body["written_report"]).report
    usage = UsageResponse.model_validate(body["written_report_usage"])
    assert report is not None and report.mode is ReportMode.FULL
    assert report.grounding is not None and report.grounding.passed
    assert not report.grounding.fallback
    assert [s.key for s in report.sections] == [key for key, _ in SECTIONS]
    assert all(s.text for s in report.sections)
    ids = {c.id for c in report.claims}
    assert all(i in ids for s in report.sections for i in s.claim_ids)
    assert usage.calls == len(report.sections) and usage.spent_usd > 0
