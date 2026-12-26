from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from llm_hub import subscriptions
from llm_hub.api.schemas import (
    ChangePage,
    ChannelPage,
    FamilyPage,
    HealthRead,
    ModelVersionDetail,
    ModelVersionPage,
    OfferingPage,
    ProviderDetail,
    ProviderPage,
)
from llm_hub.api.security import rate_limiter, require_api_key
from llm_hub.catalog.service import (
    SORT_FIELDS,
    CatalogService,
    validate_capabilities,
    validate_modalities,
    validate_model_types,
    validate_offering_features,
    validate_statuses,
    validate_use_cases,
    validate_weight_access,
)
from llm_hub.config import get_settings
from llm_hub.database import get_session
from llm_hub.domain.strengths import validate_dimensions
from llm_hub.models import ApiKey

router = APIRouter(prefix="/v1", dependencies=[Depends(require_api_key)])
Limit = Annotated[int, Query(ge=1, le=100)]


def service(session: Session = Depends(get_session)) -> CatalogService:
    return CatalogService(session)


def throttle(request: Request) -> None:
    settings = get_settings()
    api_key_id = getattr(request.state, "api_key_id", None)
    identity = api_key_id or (request.client.host if request.client else "unknown")
    limit = getattr(request.state, "api_key_rate_limit", settings.rate_limit_per_minute)
    request.state.rate_limit_remaining = rate_limiter.check(identity, limit)


@router.get("/subscription", summary="Your own access", dependencies=[Depends(throttle)])
def subscription(
    key: ApiKey | None = Depends(require_api_key), session: Session = Depends(get_session)
) -> dict[str, Any]:
    """The plan behind the key that made this request, when it ends, and how much it is used."""
    return subscriptions.account(session, key)


@router.get("/health", response_model=HealthRead, dependencies=[Depends(throttle)])
def health(catalog: CatalogService = Depends(service)) -> dict:
    return catalog.health()


@router.get("/providers", response_model=ProviderPage, dependencies=[Depends(throttle)])
def providers(
    q: str | None = None,
    limit: Limit = 50,
    cursor: str | None = None,
    catalog: CatalogService = Depends(service),
) -> dict:
    return catalog.providers(q, limit, cursor)


@router.get(
    "/providers/{provider_slug}",
    response_model=ProviderDetail,
    dependencies=[Depends(throttle)],
)
def provider_detail(provider_slug: str, catalog: CatalogService = Depends(service)) -> dict:
    result = catalog.provider_detail(provider_slug)
    if not result:
        raise HTTPException(status_code=404, detail="Provider not found")
    return result


@router.get("/channels", response_model=ChannelPage, dependencies=[Depends(throttle)])
def channels(
    provider: str | None = None,
    limit: Limit = 50,
    cursor: str | None = None,
    catalog: CatalogService = Depends(service),
) -> dict:
    return catalog.channels(provider, limit, cursor)


@router.get("/model-families", response_model=FamilyPage, dependencies=[Depends(throttle)])
def families(
    provider: str | None = None,
    limit: Limit = 50,
    cursor: str | None = None,
    catalog: CatalogService = Depends(service),
) -> dict:
    return catalog.families(provider, limit, cursor)


@router.get("/model-versions", response_model=ModelVersionPage, dependencies=[Depends(throttle)])
def versions(
    q: str | None = None,
    provider: str | None = None,
    family: str | None = None,
    channel: str | None = None,
    status: str | None = None,
    model_type: str | None = None,
    capability: str | None = None,
    offering_feature: str | None = None,
    input_modality: str | None = None,
    output_modality: str | None = None,
    use_case: str | None = None,
    weight_access: str | None = None,
    strength: str | None = None,
    released_after: date | None = None,
    released_before: date | None = None,
    sort: str = "-release_date",
    limit: Limit = 20,
    cursor: str | None = None,
    catalog: CatalogService = Depends(service),
) -> dict:
    sort_name = sort.removeprefix("-")
    if sort_name not in SORT_FIELDS:
        raise HTTPException(status_code=422, detail=f"Unsupported sort field: {sort_name}")
    try:
        statuses = validate_statuses(_csv(status))
        model_types = validate_model_types(_csv(model_type))
        capabilities = validate_capabilities(_csv(capability))
        offering_features = validate_offering_features(_csv(offering_feature))
        input_modalities = validate_modalities(_csv(input_modality))
        output_modalities = validate_modalities(_csv(output_modality))
        use_cases = validate_use_cases(_csv(use_case))
        weight_access_values = validate_weight_access(_csv(weight_access))
        strength_values = validate_dimensions(_csv(strength))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return catalog.versions(
        q=q,
        provider=provider,
        family=family,
        channel=channel,
        statuses=statuses,
        model_types=model_types,
        capabilities=capabilities,
        offering_features=offering_features,
        input_modalities=input_modalities,
        output_modalities=output_modalities,
        use_cases=use_cases,
        weight_access=weight_access_values,
        strengths=strength_values,
        released_after=released_after,
        released_before=released_before,
        sort=sort,
        limit=limit,
        cursor=cursor,
    )


@router.get(
    "/model-versions/{model_id}",
    response_model=ModelVersionDetail,
    dependencies=[Depends(throttle)],
)
def version_detail(model_id: str, catalog: CatalogService = Depends(service)) -> dict:
    result = catalog.version_detail(model_id)
    if not result:
        raise HTTPException(status_code=404, detail="Model version not found")
    return result


@router.get("/offerings", response_model=OfferingPage, dependencies=[Depends(throttle)])
def offerings(
    channel: str | None = None,
    status: str | None = None,
    limit: Limit = 20,
    cursor: str | None = None,
    catalog: CatalogService = Depends(service),
) -> dict:
    return catalog.offerings(channel, status, limit, cursor)


@router.get("/changes", response_model=ChangePage, dependencies=[Depends(throttle)])
def changes(
    since: datetime | None = None,
    event_type: str | None = None,
    limit: Limit = 20,
    cursor: str | None = None,
    catalog: CatalogService = Depends(service),
) -> dict:
    return catalog.changes(since, event_type, limit, cursor)


def _csv(value: str | None) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()] if value else []
