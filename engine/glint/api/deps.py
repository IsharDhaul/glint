"""Request dependencies shared by the routers."""

from typing import Annotated

from fastapi import Depends, Request

from glint.api.build import Build, BuildManager


def builds(request: Request) -> BuildManager:
    return request.app.state.builds


def current_build(manager: Annotated[BuildManager, Depends(builds)]) -> Build:
    """The build to serve; 503 NO_BUILD / SCHEMA_MISMATCH when there isn't a usable one."""
    return manager.get()


CurrentBuild = Annotated[Build, Depends(current_build)]
Builds = Annotated[BuildManager, Depends(builds)]
