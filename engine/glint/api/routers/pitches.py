"""`/api/pitches…` (WT-32): pitches and exports. 501 until WT-32."""

from fastapi import APIRouter, Response

from glint.api.errors import not_implemented
from glint.contracts.pitch import PitchRequest, PitchResponse

router = APIRouter(tags=["pitches"])

PPTX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


@router.post("/api/pitches")
def create_pitch(body: PitchRequest) -> PitchResponse:
    raise not_implemented("WT-32")


@router.get("/api/pitches/{pitch_id}")
def get_pitch(pitch_id: str) -> PitchResponse:
    raise not_implemented("WT-32")


@router.get(
    "/api/pitches/{pitch_id}/deck.pptx",
    response_class=Response,
    responses={200: {"content": {PPTX_MEDIA_TYPE: {}}, "description": "The deck (Assay theme)"}},
)
def get_deck(pitch_id: str) -> Response:
    raise not_implemented("WT-32")
