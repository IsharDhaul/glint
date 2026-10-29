from glint.contracts.api import ErrorCode, ErrorResponse, HealthResponse


def test_error_model_shape() -> None:
    e = ErrorResponse(build_id=None, error=ErrorCode.NOT_IMPLEMENTED, message="later")
    assert e.model_dump() == {
        "build_id": None,
        "error": "NOT_IMPLEMENTED",
        "message": "later",
        "path": None,
    }


def test_health_default() -> None:
    assert HealthResponse(build_id="b1").status == "ok"
