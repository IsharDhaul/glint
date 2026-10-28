"""FastAPI app factory. Every §5.5 router is registered here (WT-00); WT-08/12/13 fill the router
modules and never edit this file."""

from fastapi import FastAPI

import glint
from glint.api.errors import install_error_handlers
from glint.api.routers import catalog, companies, health, meta, nl, saved, screen
from glint.contracts.api import ErrorResponse

ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    status: {"model": ErrorResponse, "description": desc}
    for status, desc in [
        (404, "UNKNOWN_TICKER / UNKNOWN_PRESET / UNKNOWN_METRIC"),
        (422, "INVALID_SCREEN / INVALID_REQUEST, with the field path"),
        (500, "INTERNAL"),
        (501, "NOT_IMPLEMENTED"),
        (503, "NO_BUILD / SCHEMA_MISMATCH"),
    ]
}


def create_app() -> FastAPI:
    app = FastAPI(
        title="Glint API",
        separate_input_output_schemas=False,
        version=glint.__version__,
        description=(
            "Fundamentals-first US stock screener. Educational tool. Not investment advice."
        ),
    )
    install_error_handlers(app)
    for module in (health, meta, catalog, screen, companies, saved, nl):
        app.include_router(module.router, responses=ERROR_RESPONSES)
    return app
