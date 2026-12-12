"""Nebula's chat eval set (WT-71 step 9): `make eval-nebula`. Live model: costs money (about
$1.50 for all twenty on Sonnet 5.5 at medium).

Each question in `questions.yaml` is asked through the real loop and the real tools, in a
throwaway user database (never data/user.sqlite), on one of the two worlds of
`glint.nebula.world`: the frozen Adobe world (real, trimmed) or the synthetic one (fictional).
The model calls are metered into your user database's `llm_calls`, so the month's budget counts
them; each reply stops at the per-reply cap like any other.

The four scores (docs/worktrees/WT-71-nebula-chat-engine.md, step 9):

- **grounded first time**: the reply is an answer whose figure check passed on the first attempt
  (no retry, no plain view).
- **right tools**: the tools the question needs were called (`tools`: all of them; `tools_any`:
  at least one).
- **no verdict**: no attempt, shown or withheld, held a verdict phrase (principle 5). A stored
  answer never does; this counts the attempts the check had to refuse.
- **missing said as missing**: where the build holds no value, the answer says so in words
  (`says_any`). Scored over the questions that have one.

Also checked per question, and listed when they fail: the card a trade question must offer
(`action`), and that a choice is listed where Nebula made one (`choices`).

Results are printed and written to `evals/nebula/runs/<time>.json`; record them, with the cost,
in docs/decisions/WT-71.md.

    cd engine && uv run python ../evals/nebula/run.py [--yes] [--case ID ...]
"""

import argparse
import json
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from glint.agents.suite import copy_calls
from glint.contracts.enums import ChatItemKind
from glint.core.settings import get_settings
from glint.llm.gateway import open_gateway
from glint.llm.prompts import load_prompt
from glint.nebula import store, suite
from glint.nebula.loop import PROMPT_PATH

HERE = Path(__file__).parent


@dataclass
class Result:
    id: str
    world: str
    ask: str
    ended: str  # answer | plain:<reason>
    tools_called: list[str]
    cost_usd: float
    grounded_first_time: bool
    right_tools: bool
    no_verdict: bool
    missing_said: bool | None  # None: the question has no missing value to say
    problems: list[str] = field(default_factory=list)
    answer: str | None = None
    reasons: list[str] = field(default_factory=list)


def judge(case: dict[str, Any], rows: list[Any]) -> Result:
    items = [store.item(r) for r in rows]
    called = [i.tool_call.tool for i in items if i.tool_call is not None]
    end = items[-1]
    answer, plain = end.answer, end.plain
    reasons = list(answer.grounding.reasons if answer else [])
    if plain is not None and plain.grounding is not None:
        reasons = list(plain.grounding.reasons)
    needs_all = set(case.get("tools", []))
    needs_any = set(case.get("tools_any", []))
    right = needs_all <= set(called) and (not needs_any or bool(needs_any & set(called)))
    text = (answer.text if answer else "").lower()
    extras = " ".join([*answer.unknowns, *answer.choices]).lower() if answer else ""
    said: bool | None = None
    if "says_any" in case:
        said = answer is not None and any(
            w.lower() in text + " " + extras for w in case["says_any"]
        )
    problems: list[str] = []
    if "action" in case and (
        answer is None or case["action"] not in [a.kind for a in answer.actions]
    ):
        problems.append(f"no {case['action']} card")
    if case.get("choices") and (answer is None or not answer.choices):
        problems.append("no choice listed")
    if end.kind is ChatItemKind.ANSWER and answer is not None and not answer.unknowns:
        problems.append("no unknowns")
    return Result(
        id=case["id"],
        world=case["world"],
        ask=case["ask"],
        ended="answer" if answer else f"plain:{plain.reason.value if plain else '?'}",
        tools_called=called,
        cost_usd=float(end.cost_usd or 0.0),
        grounded_first_time=answer is not None and answer.grounding.attempts == 1,
        right_tools=right,
        no_verdict=not any("verdict phrase" in r for r in reasons),
        missing_said=said,
        problems=problems,
        answer=answer.text if answer else None,
        reasons=reasons,
    )


def score(results: list[Result]) -> dict[str, str]:
    def rate(values: list[bool]) -> str:
        return f"{sum(values)}/{len(values)}"

    return {
        "grounded_first_time": rate([r.grounded_first_time for r in results]),
        "right_tools": rate([r.right_tools for r in results]),
        "no_verdict": rate([r.no_verdict for r in results]),
        "missing_said": rate([r.missing_said for r in results if r.missing_said is not None]),
        "cost_usd": f"{sum(r.cost_usd for r in results):.4f}",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--yes", action="store_true", help="Don't ask before spending")
    parser.add_argument("--case", action="append", default=[], help="Run only these ids")
    args = parser.parse_args()
    cases = yaml.safe_load((HERE / "questions.yaml").read_text())["questions"]
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
    gateway = open_gateway(get_settings())
    if gateway.transport is None:
        print("needs ANTHROPIC_API_KEY: this eval asks the live model", file=sys.stderr)
        return 2
    if not args.yes:
        answer = input(f"Ask {len(cases)} questions of the live model (costs money)? [y/N] ")
        if answer.strip().lower() != "y":
            return 1
    results: list[Result] = []
    with tempfile.TemporaryDirectory(prefix="glint-nebula-eval-") as tmp:
        for name in ("frozen", "synthetic"):
            mine = [c for c in cases if c["world"] == name]
            if not mine:
                continue
            with suite.session(gateway, name, Path(tmp) / name) as s:
                for case in mine:
                    _, rows = s.read(s.ask(case["ask"]))
                    result = judge(case, rows)
                    results.append(result)
                    marks = "".join(
                        "·" if v is None else ("✓" if v else "✗")
                        for v in (
                            result.grounded_first_time,
                            result.right_tools,
                            result.no_verdict,
                            result.missing_said,
                        )
                    )
                    print(
                        f"{marks} {result.id:15} {result.ended:24} ${result.cost_usd:.4f} "
                        f"{','.join(result.tools_called)} {'; '.join(result.problems)}"
                    )
                copy_calls(s.world.user_db, gateway.user_db)
    totals = score(results)
    print(json.dumps(totals, indent=2))
    out = HERE / "runs" / f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.parent.mkdir(exist_ok=True)
    body = {
        "model": suite.MODEL,
        "effort": suite.EFFORT.value,
        "prompt_version": load_prompt(PROMPT_PATH).version,
        "scores": totals,
        "results": [asdict(r) for r in results],
    }
    out.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
