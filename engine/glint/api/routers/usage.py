"""`GET /api/usage` (WT-21): month-to-date model spend against the budget, for the current owner."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from fastapi import APIRouter

from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.contracts.api import ErrorCode
from glint.contracts.llm import UsageResponse
from glint.core.settings import get_settings
from glint.llm.config import GatewayConfig
from glint.llm.usage import usage_summary

router = APIRouter(tags=["llm"])


@router.get("/api/usage")
def get_usage(owner: CurrentOwner, db: UserDb) -> UsageResponse:
    cfg = GatewayConfig.resolve(get_settings())
    try:
        with closing(db.connect()) as con:
            return usage_summary(con, owner.id, datetime.now(UTC), cfg)
    except sqlite3.Error as exc:
        raise ApiError(503, ErrorCode.USER_DB_UNAVAILABLE, f"user database: {exc}") from exc
