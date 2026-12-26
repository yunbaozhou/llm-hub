from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from llm_hub import subscriptions
from llm_hub.api.admin_schemas import (
    ManualAction,
    ManualModelWrite,
    ManualProviderWrite,
    SubscriptionCreate,
)
from llm_hub.api.admin_security import require_admin_key
from llm_hub.database import get_session
from llm_hub.models import Subscription
from llm_hub.pipeline.manual import ManualCatalogError, ManualCatalogService
from llm_hub.pipeline.manual_providers import ManualProviderService

router = APIRouter(
    prefix="/admin/api",
    dependencies=[Depends(require_admin_key)],
    include_in_schema=False,
)
SessionDependency = Annotated[Session, Depends(get_session)]


def service(session: SessionDependency) -> ManualCatalogService:
    return ManualCatalogService(session)


CatalogDependency = Annotated[ManualCatalogService, Depends(service)]


def provider_service(session: SessionDependency) -> ManualProviderService:
    return ManualProviderService(session)


ProviderDependency = Annotated[ManualProviderService, Depends(provider_service)]


@router.get("/options")
def options(catalog: CatalogDependency) -> dict[str, Any]:
    return catalog.options()


@router.get("/models")
def models(
    catalog: CatalogDependency,
    q: str | None = None,
    provider_id: str | None = None,
    publication: str = "all",
    sort: str = "-updated_at",
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    try:
        return catalog.list_models(
            q=q,
            provider_id=provider_id,
            publication=publication,
            sort=sort,
            page=page,
            limit=limit,
        )
    except ManualCatalogError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/models", status_code=status.HTTP_201_CREATED)
def create_model(
    payload: ManualModelWrite,
    catalog: CatalogDependency,
) -> dict[str, Any]:
    return _write(lambda: catalog.create(payload))


@router.put("/models/{model_id}")
def update_model(
    model_id: str,
    payload: ManualModelWrite,
    catalog: CatalogDependency,
) -> dict[str, Any]:
    return _write(lambda: catalog.update(model_id, payload))


@router.post("/models/{model_id}/invalidate")
def invalidate_model(
    model_id: str,
    payload: ManualAction,
    catalog: CatalogDependency,
) -> dict[str, Any]:
    return _write(lambda: catalog.set_active(model_id, active=False, reason=payload.reason))


@router.post("/models/{model_id}/restore")
def restore_model(
    model_id: str,
    payload: ManualAction,
    catalog: CatalogDependency,
) -> dict[str, Any]:
    return _write(lambda: catalog.set_active(model_id, active=True, reason=payload.reason))


@router.delete("/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(
    model_id: str,
    payload: ManualAction,
    catalog: CatalogDependency,
) -> Response:
    _write(lambda: catalog.delete(model_id, reason=payload.reason))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/providers")
def providers(
    catalog: ProviderDependency,
    q: str | None = None,
    publication: str = "all",
    sort: str = "name",
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    try:
        return catalog.list_providers(
            q=q,
            publication=publication,
            sort=sort,
            page=page,
            limit=limit,
        )
    except ManualCatalogError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/providers", status_code=status.HTTP_201_CREATED)
def create_provider(
    payload: ManualProviderWrite,
    catalog: ProviderDependency,
) -> dict[str, Any]:
    return _write(lambda: catalog.create(payload))


@router.put("/providers/{provider_id}")
def update_provider(
    provider_id: str,
    payload: ManualProviderWrite,
    catalog: ProviderDependency,
) -> dict[str, Any]:
    return _write(lambda: catalog.update(provider_id, payload))


@router.post("/providers/{provider_id}/invalidate")
def invalidate_provider(
    provider_id: str,
    payload: ManualAction,
    catalog: ProviderDependency,
) -> dict[str, Any]:
    return _write(lambda: catalog.set_active(provider_id, active=False, reason=payload.reason))


@router.post("/providers/{provider_id}/restore")
def restore_provider(
    provider_id: str,
    payload: ManualAction,
    catalog: ProviderDependency,
) -> dict[str, Any]:
    return _write(lambda: catalog.set_active(provider_id, active=True, reason=payload.reason))


@router.delete("/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(
    provider_id: str,
    payload: ManualAction,
    catalog: ProviderDependency,
) -> Response:
    _write(lambda: catalog.delete(provider_id, reason=payload.reason))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _write[T](operation: Callable[[], T]) -> T:
    try:
        return operation()
    except ManualCatalogError as exc:
        code = 404 if "not found" in str(exc).lower() else 422
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="A record with the same stable identifier already exists",
        ) from exc


# Subscriptions: one plan, one year. Payment is taken outside the service; these calls
# record it. A key is returned only by the call that creates it.
def _subscription(session: Session, subscription_id: str) -> Subscription:
    found = session.get(Subscription, subscription_id)
    if not found:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return found


@router.get("/subscriptions")
def list_subscriptions(session: SessionDependency) -> dict[str, Any]:
    rows = session.scalars(select(Subscription).order_by(Subscription.created_at.desc())).all()
    return {"data": [subscriptions.describe(session, row) for row in rows]}


@router.post("/subscriptions", status_code=status.HTTP_201_CREATED)
def create_subscription(payload: SubscriptionCreate, session: SessionDependency) -> dict[str, Any]:
    try:
        created, raw_key = subscriptions.create(session, payload.email, payload.name, payload.note)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"subscription": subscriptions.describe(session, created), "api_key": raw_key}


@router.post("/subscriptions/{subscription_id}/renew")
def renew_subscription(subscription_id: str, session: SessionDependency) -> dict[str, Any]:
    renewed = subscriptions.renew(session, _subscription(session, subscription_id))
    return {"subscription": subscriptions.describe(session, renewed)}


@router.post("/subscriptions/{subscription_id}/cancel")
def cancel_subscription(subscription_id: str, session: SessionDependency) -> dict[str, Any]:
    cancelled = subscriptions.cancel(session, _subscription(session, subscription_id))
    return {"subscription": subscriptions.describe(session, cancelled)}


@router.post("/subscriptions/{subscription_id}/keys", status_code=status.HTTP_201_CREATED)
def replace_subscription_key(subscription_id: str, session: SessionDependency) -> dict[str, Any]:
    found = _subscription(session, subscription_id)
    raw_key = subscriptions.replace_key(session, found)
    return {"subscription": subscriptions.describe(session, found), "api_key": raw_key}
