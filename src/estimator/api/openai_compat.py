"""OpenAI-compatible endpoints that Open WebUI calls (DEVELOPER_PLAN §7.1, ADR-0008).

Each enabled profile is exposed as one model. Chat completions live in
`estimator.api.chat_completions`.
"""

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from estimator.api.auth import require_api_key
from estimator.orchestrator.profiles import ProfileRegistry

router = APIRouter(prefix="/v1", tags=["openai"], dependencies=[Depends(require_api_key)])


class ModelCard(BaseModel):
    id: str
    object: Literal["model"] = "model"
    created: int
    owned_by: str = "estimator"
    name: str


class ModelList(BaseModel):
    object: Literal["list"] = "list"
    data: list[ModelCard]


@router.get("/models")
async def list_models(request: Request) -> ModelList:
    registry: ProfileRegistry = request.app.state.profiles
    created: int = request.app.state.profiles_loaded_at
    return ModelList(
        data=[
            ModelCard(id=p.id, created=created, name=p.spec.display_name)
            for p in registry.enabled()
        ]
    )
