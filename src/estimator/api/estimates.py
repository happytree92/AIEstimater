"""Internal estimate calculator. This route is never exposed as an LLM tool."""

from fastapi import APIRouter, Depends

from estimator.api.auth import require_api_key
from estimator.api.errors import OpenAIError
from estimator.engine.preview import Draft, Preview, preview

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.post("/v1/estimates/preview")
async def preview_estimate(draft: Draft) -> Preview:
    try:
        return preview(draft)
    except ValueError as exc:
        raise OpenAIError(400, "Amount exceeds the supported range.", code="amount_range") from exc
