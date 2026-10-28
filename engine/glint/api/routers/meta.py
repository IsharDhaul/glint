from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter

from glint.api.build import build_db_path, connect_read_only, read_pointer
from glint.api.errors import ApiError
from glint.contracts.api import AsOf, ErrorCode, MetaResponse, UniverseCounts
from glint.contracts.db import DB_SCHEMA_VERSION, CurrentPointer
from glint.contracts.enums import Kind
from glint.core.errors import ContractError

router = APIRouter(tags=["meta"])

NO_BUILD_WARNING = "No build yet: run `glint fixtures synthetic` or `glint refresh`."


def _as_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _as_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


@router.get("/api/meta")
def meta() -> MetaResponse:
    try:
        pointer = read_pointer()
    except ContractError as exc:
        raise ApiError(503, ErrorCode.NO_BUILD, exc.message) from exc
    if pointer is None:
        return MetaResponse(
            build_id=None,
            synthetic=False,
            db_schema_version=None,
            built_at=None,
            as_of=AsOf(fundamentals=None, prices=None),
            universe_counts=None,
            source_timestamps={},
            last_run=None,
            warnings=[NO_BUILD_WARNING],
        )
    if pointer.db_schema_version != DB_SCHEMA_VERSION:
        raise ApiError(
            503,
            ErrorCode.SCHEMA_MISMATCH,
            f"Build schema v{pointer.db_schema_version} != engine v{DB_SCHEMA_VERSION}: rebuild.",
        )
    db_path = build_db_path(pointer)
    if not db_path.exists():
        raise ApiError(503, ErrorCode.NO_BUILD, f"current.json points at missing {db_path.name}")
    return meta_from_build(pointer, db_path)


def meta_from_build(pointer: CurrentPointer, db_path: Path) -> MetaResponse:
    """MetaResponse for one build file (also used to export web/mocks/meta.json).

    The build's own `build_meta` is authoritative: a pointer can't hide a synthetic build or a
    schema mismatch."""
    with connect_read_only(db_path) as con:
        kv = dict(con.execute("SELECT key, value FROM build_meta").fetchall())
    if kv.get("db_schema_version") != str(DB_SCHEMA_VERSION):
        raise ApiError(
            503,
            ErrorCode.SCHEMA_MISMATCH,
            f"Build schema v{kv.get('db_schema_version')} != engine v{DB_SCHEMA_VERSION}: rebuild.",
        )
    with connect_read_only(db_path) as con:
        rows = con.execute(
            "SELECT kind, exchange, is_foreign_filer, is_stale FROM metrics_snapshot"
        ).fetchall()
    by_kind: dict[str, int] = {}
    by_exchange: dict[str, int] = {}
    for kind, exchange, _, _ in rows:
        by_kind[kind] = by_kind.get(kind, 0) + 1
        by_exchange[exchange or "unknown"] = by_exchange.get(exchange or "unknown", 0) + 1
    synthetic = (
        pointer.synthetic or kv.get("synthetic") == "true" or Kind.SYNTHETIC.value in by_kind
    )
    warnings: list[str] = []
    if synthetic:
        warnings.append("Synthetic data: not real companies or numbers.")
    return MetaResponse(
        build_id=pointer.build_id,
        synthetic=synthetic,
        db_schema_version=int(kv["db_schema_version"]),
        built_at=pointer.created_at,
        as_of=AsOf(
            fundamentals=_as_datetime(kv.get("as_of_fundamentals")),
            prices=_as_date(kv.get("as_of_prices")),
        ),
        universe_counts=UniverseCounts(
            companies=len(rows),
            by_kind=by_kind,
            by_exchange=by_exchange,
            foreign_filers=sum(1 for r in rows if r[2]),
            stale=sum(1 for r in rows if r[3]),
        ),
        source_timestamps={},
        last_run=None,
        warnings=warnings,
    )
