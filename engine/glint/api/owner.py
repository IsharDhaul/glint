"""The `current_owner` dependency (WT-18). One local owner, no login, until Glint is shared (D4).

Every router that reads or writes user data takes `CurrentOwner` and filters by its id, so a
multi-user Glint later changes this function and nothing else.
"""

import sqlite3
from typing import Annotated

from fastapi import Depends, Request

from glint.api.errors import ApiError
from glint.contracts.api import ErrorCode
from glint.contracts.user import OwnerRow
from glint.user.db import UserDatabase, UserDbError


def user_database(request: Request) -> UserDatabase:
    return request.app.state.user_db


def current_owner(db: Annotated[UserDatabase, Depends(user_database)]) -> OwnerRow:
    """503 USER_DB_UNAVAILABLE if user.sqlite can't be opened; the screener keeps working."""
    try:
        return db.ensure()
    except (UserDbError, sqlite3.Error) as exc:
        raise ApiError(503, ErrorCode.USER_DB_UNAVAILABLE, f"user database: {exc}") from exc


CurrentOwner = Annotated[OwnerRow, Depends(current_owner)]
UserDb = Annotated[UserDatabase, Depends(user_database)]
