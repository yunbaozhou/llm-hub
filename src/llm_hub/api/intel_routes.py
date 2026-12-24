"""Strength-aware endpoints: what each model is good at, and which one to pick."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from llm_hub.api.intel_schemas import (
    Comparison,
    ModelCardList,
    ModelProfile,
    RecommendationList,
    StrengthIndex,
)
from llm_hub.api.routes import _csv, throttle
from llm_hub.api.security import require_api_key
from llm_hub.catalog.intel import MAX_COMPARE, IntelService
from llm_hub.catalog.service import validate_modalities, validate_offering_features
from llm_hub.database import get_session
from llm_hub.domain.strengths import validate_dimensions

router = APIRouter(
    prefix="/v1", tags=["strengths"], dependencies=[Depends(require_api_key), Depends(throttle)]
)
Lang = Annotated[Literal["en", "zh"], Query(description="Language of labels and summaries.")]


def intel(session: Session = Depends(get_session)) -> IntelService:
    return IntelService(session)


@router.get("/strengths", response_model=StrengthIndex, summary="Strength taxonomy")
def strengths(lang: Lang = "en", service: IntelService = Depends(intel)) -> dict[str, Any]:
    """Every strength dimension, evidence basis and benchmark the catalog uses."""
    return service.strengths_index(lang)


@router.get("/models", response_model=ModelCardList, summary="Search models")
def models(
    q: str | None = Query(default=None, description="Name or API model id fragment."),
    provider: str | None = None,
    strength: str | None = Query(default=None, description="Keep models with this strength."),
    include_stale: bool = Query(
        default=True, description="Include records last verified more than a year ago."
    ),
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    """Compact model cards, newest first. Use `/v1/model-versions` for field-level evidence."""
    try:
        if strength:
            validate_dimensions([strength])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "data": service.search(
            q=q,
            provider=provider,
            strength=strength,
            include_stale=include_stale,
            limit=limit,
            lang=lang,
        )
    }


@router.get("/models/{model_id}/profile", response_model=ModelProfile, summary="Model profile")
def profile(
    model_id: str, lang: Lang = "en", service: IntelService = Depends(intel)
) -> dict[str, Any]:
    """One model's strengths with evidence, plus how to call it, limits and price.

    `model_id` accepts a catalog id, a slug or an API model id such as `gpt-6.2-sol`.
    """
    result = service.profile(model_id, lang)
    if not result:
        raise HTTPException(status_code=404, detail="Model not found")
    return result


@router.get(
    "/recommendations", response_model=RecommendationList, summary="Recommend models for a task"
)
def recommendations(
    strength: str | None = Query(
        default=None, description="Comma-separated strength ids from `/v1/strengths`."
    ),
    task: str | None = Query(
        default=None,
        max_length=400,
        description="Free-text task. Mapped to strengths by fixed keywords, never by a model.",
    ),
    provider: str | None = None,
    min_context: int | None = Query(default=None, ge=1),
    input_modality: str | None = Query(default=None, description="Comma-separated modalities."),
    feature: str | None = Query(default=None, description="Comma-separated API features."),
    open_weights: bool | None = None,
    max_input_price: float | None = Query(
        default=None, ge=0, description="USD per 1M input tokens on the first price tier."
    ),
    include_stale: bool = False,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    """Rank models by evidenced strengths. The response states the ordering method."""
    try:
        wanted = validate_dimensions(_csv(strength))
        modalities = validate_modalities(_csv(input_modality))
        features = validate_offering_features(_csv(feature))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return service.recommend(
        strengths=wanted,
        task=task,
        provider=provider,
        min_context=min_context,
        input_modalities=modalities,
        features=features,
        open_weights=open_weights,
        max_input_price=max_input_price,
        include_stale=include_stale,
        limit=limit,
        lang=lang,
    )


@router.get("/comparisons", response_model=Comparison, summary="Compare models side by side")
def comparisons(
    models: str = Query(description=f"Two to {MAX_COMPARE} comma-separated ids, slugs or API ids."),
    lang: Lang = "en",
    service: IntelService = Depends(intel),
) -> dict[str, Any]:
    identifiers = _csv(models)
    if not 2 <= len(identifiers) <= MAX_COMPARE:
        raise HTTPException(
            status_code=422, detail=f"Provide between 2 and {MAX_COMPARE} models to compare."
        )
    return service.compare(identifiers, lang)
