"""The four samples on Home (WT-59): web/mocks/home.json.

Home's exhibits are real Glint output, frozen and labelled "Illustrative sample" (DUNE.md D7):
a preset run on a real build, a stored research report, a stored pitch and a recorded debate.
Every figure is copied from the API's answer as it stands, with what it came from: build id,
report and pitch ids, the claim's accession and filing date. Nothing here is computed, rounded
or typed in, and only figures are kept: words a model wrote stay exactly as stored.

Run from web/, against a running API on a real build (not the synthetic one):
    GLINT_API=http://localhost:8000 python3 scripts/home-sample.py [TICKER] [PRESET]
Defaults: ADBE and quality-compounders. Only GET requests and the screen read (POST /api/screen,
which computes and stores nothing) are made; no model is called.
"""

import json
import os
import re
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

API = os.environ.get("GLINT_API", "http://localhost:8000").rstrip("/")
OUT = Path(__file__).resolve().parents[1] / "mocks" / "home.json"
TICKER = (sys.argv[1] if len(sys.argv) > 1 else "ADBE").upper()
PRESET = sys.argv[2] if len(sys.argv) > 2 else "quality-compounders"
# How many result rows the screen sample shows, and the claims the report sample quotes.
ROWS = 4
REPORT_CLAIMS = ["metric.roic", "metric.sbc_to_revenue", "line.buybacks.ttm", "line.fcf.ttm"]


def get(path: str) -> dict:
    with urllib.request.urlopen(API + path) as r:
        return json.load(r)


def post(path: str, body: dict) -> dict:
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), headers={"content-type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def first_sentence(text: str) -> str:
    """The text up to and including its first full stop followed by a space: a verbatim prefix."""
    m = re.search(r"^.+?[.!?](?=\s|$)", text.strip(), flags=re.S)
    return m.group(0) if m else text.strip()


def claim(report: dict, key: str) -> dict:
    found = [c for c in report["claims"] if c["key"] == key]
    if not found:
        raise SystemExit(f"{TICKER}'s report has no claim {key}")
    c = found[0]
    return {k: c[k] for k in ("key", "value", "unit", "basis", "period_end", "accession", "filed", "build_id")}


def main() -> None:
    meta = get("/api/meta")
    if meta.get("synthetic"):
        raise SystemExit("This API serves a synthetic build: Home's samples must come from a real one.")
    company = get(f"/api/companies/{TICKER}")["company"]
    name = company.get("display_name") or company["name"]
    urls = {s["accn"]: s["url"] for s in get(f"/api/companies/{TICKER}").get("sources", [])}

    # 1. Screen: the preset on the current build, its funnel and its first rows.
    preset = get(f"/api/presets/{PRESET}")["preset"]
    run = post("/api/screen", preset["screen"])
    rows = [
        {"ticker": r["ticker"], "name": r.get("display_name") or r["name"], "roic": r["values"].get("roic"), "gross_margin": r["values"].get("gross_margin")}
        for r in run["results"][:ROWS]
    ]
    screen = {
        "preset_id": PRESET,
        "name": preset["screen"]["name"],
        "build_id": run["build_id"],
        "as_of": run.get("as_of"),
        "funnel": [{"label": f["label"], "remaining": f["remaining"], "removed": f["removed"], "removed_missing": f["removed_missing"]} for f in run["funnel"]],
        "total": run["total"],
        "rows": rows,
        "rank": next((r["rank"] for r in run["results"] if r["ticker"] == TICKER), None),
    }

    # 2. Report: the newest stored report and four of its claims.
    report = get(f"/api/research/{TICKER}")["report"]
    if report is None:
        raise SystemExit(f"No stored report for {TICKER}: run `glint research {TICKER} --no-llm` first.")
    claims = {c: claim(report, c) for c in REPORT_CLAIMS}
    for c in claims.values():
        c["url"] = urls.get(c["accession"])

    # 3. Pitch: the newest stored long pitch, its variant view and the revenue it charts.
    pitches = [p for p in get("/api/pitches")["pitches"] if p["ticker"] == TICKER and p["direction"] == "long"]
    if not pitches:
        raise SystemExit(f"No stored long pitch for {TICKER}: run `glint pitch {TICKER} --long` first.")
    pitch = get(f"/api/pitches/{pitches[0]['id']}")["pitch"]
    pitch_report = report if report["id"] == pitch["report_id"] else get(f"/api/research/reports/{pitch['report_id']}")["report"]
    sections = [s for s in pitch["sections"] if s["key"] != "sizing"]
    variant = next(s for s in sections if s["key"] == "variant_view")
    revenue = sorted((c for c in pitch_report["claims"] if c["key"].startswith("history.revenue_ttm.fy.")), key=lambda c: c["period_end"])
    sample_pitch = {
        "id": pitch["id"],
        "report_id": pitch["report_id"],
        "direction": pitch["direction"],
        "prompt_version": pitch["prompt_version"],
        "created_at": pitch["created_at"],
        "slide": {"index": [s["key"] for s in sections].index("variant_view") + 1, "of": len(sections), "title": variant["title"], "text": variant["text"]},
        "revenue": [{"period_end": c["period_end"], "value": c["value"], "accession": c["accession"]} for c in revenue],
        "max_size": pitch["sizing"]["max_size"],
    }

    # 4. Debate: the newest decided debate, one sentence of each agent's turn, the checks and the decision.
    debates = [d for d in get("/api/room/debates")["debates"] if d["ticker"] == TICKER and d["status"] == "decided"]
    if not debates:
        raise SystemExit(f"No decided debate for {TICKER}.")
    debate = get(f"/api/room/debates/{debates[0]['id']}")["debate"]
    by_agent = {}
    for t in debate["turns"]:
        by_agent[t["agent"]] = t  # the last turn of each agent wins: the analyst's revision
    first = next(t for t in debate["turns"] if t["agent"] == "analyst")
    turns = [
        {"agent": "analyst", "model": first["model"], "size": first["output"]["size"], "text": first_sentence(first["output"]["thesis"])},
        {"agent": "risk", "model": by_agent["risk"]["model"], "size": by_agent["risk"]["output"]["max_size"], "text": first_sentence(by_agent["risk"]["output"]["reasons"])},
        {"agent": "pm", "model": by_agent["pm"]["model"], "size": by_agent["pm"]["output"]["size"], "text": first_sentence(by_agent["pm"]["output"]["reasons"])},
    ]
    last_check = debate["checks"][-1]
    sample_debate = {
        "id": debate["id"],
        "action": debate["proposal"]["action"],
        "created_at": debate["created_at"],
        "turns": turns,
        "grounded": all(t["grounded"] for t in debate["turns"]),
        "checks": {"stage": last_check["stage"], "limits": len(last_check["results"]), "passed": sum(1 for r in last_check["results"] if r["passed"])},
        "decision": {"outcome": debate["decision"]["outcome"], "size": debate["decision"]["size"], "mode": debate["decision"]["mode"]},
    }

    out = {
        "note": "Written by web/scripts/home-sample.py from a real build. Never hand-edit.",
        "made_at": datetime.now(UTC).strftime("%Y-%m-%d"),
        "build_id": meta["build_id"],
        "company": {"ticker": TICKER, "name": name, "cik": company["cik"]},
        "screen": screen,
        "report": {"id": report["id"], "build_id": report["build_id"], "mode": report["mode"], "claims": claims},
        "pitch": sample_pitch,
        "debate": sample_debate,
    }
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {OUT} (build {meta['build_id']}, {TICKER})")


if __name__ == "__main__":
    main()
