"""The `current_owner` dependency (WT-18). One local owner, no login, until Glint is shared (D4).

Every router that reads or writes user data takes `CurrentOwner` and filters by its id, so a
multi-user Glint later changes this function and nothing else.
"""

from typing import Annotated

from fastapi import Depends, Request

from glint.contracts.user import OwnerRow
from glint.user.db import UserDatabase


def user_database(request: Request) -> UserDatabase:
    return request.app.state.user_db


def current_owner(db: Annotated[UserDatabase, Depends(user_database)]) -> OwnerRow:
    return db.ensure()


CurrentOwner = Annotated[OwnerRow, Depends(current_owner)]
UserDb = Annotated[UserDatabase, Depends(user_database)]
