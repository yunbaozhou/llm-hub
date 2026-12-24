from __future__ import annotations

from typing import Any, cast
from uuid import uuid4

from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from llm_hub.api.admin_schemas import ManualProviderWrite
from llm_hub.catalog.provider_metadata import provider_local_logo_url
from llm_hub.models import ChangeEvent, Channel, ModelFamily, ModelVersion, Provider, Source
from llm_hub.pipeline.manual import ManualCatalogError

PROVIDER_SORTS = {
    "name": asc(Provider.name),
    "-name": desc(Provider.name),
    "-updated_at": desc(Provider.updated_at),
    "updated_at": asc(Provider.updated_at),
    "-created_at": desc(Provider.created_at),
}


class ManualProviderService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_providers(
        self,
        *,
        q: str | None,
        publication: str,
        sort: str,
        page: int,
        limit: int,
    ) -> dict[str, Any]:
        if sort not in PROVIDER_SORTS:
            raise ManualCatalogError("Unsupported provider sort field")

        family_count = self._count(ModelFamily, ModelFamily.provider_id).label("family_count")
        model_count = self._count(ModelVersion, ModelVersion.provider_id).label("model_count")
        channel_count = self._count(Channel, Channel.provider_id).label("channel_count")
        source_count = self._count(Source, Source.provider_id).label("source_count")
        statement = select(
            Provider, family_count, model_count, channel_count, source_count
        )
        if q:
            pattern = f"%{q.strip()}%"
            statement = statement.where(
                or_(
                    Provider.name.ilike(pattern),
                    Provider.slug.ilike(pattern),
                    Provider.headquarters.ilike(pattern),
                )
            )
        if publication == "active":
            statement = statement.where(Provider.is_active.is_(True))
        elif publication == "inactive":
            statement = statement.where(Provider.is_active.is_(False))
        elif publication != "all":
            raise ManualCatalogError("Unsupported provider publication filter")

        total = int(
            self.session.scalar(
                select(func.count()).select_from(statement.order_by(None).subquery())
            )
            or 0
        )
        active_total = int(
            self.session.scalar(
                select(func.count()).select_from(
                    statement.where(Provider.is_active.is_(True)).order_by(None).subquery()
                )
            )
            or 0
        )
        total_pages = max(1, (total + limit - 1) // limit)
        current_page = min(page, total_pages)
        statement = (
            statement.order_by(desc(Provider.is_active), PROVIDER_SORTS[sort], asc(Provider.id))
            .offset((current_page - 1) * limit)
            .limit(limit)
        )

        rows = self.session.execute(statement).all()
        data = []
        for row in rows:
            data.append(
                self._serialize(
                    cast(Provider, row[0]),
                    family_count=int(cast(int, row[1])),
                    model_count=int(cast(int, row[2])),
                    channel_count=int(cast(int, row[3])),
                    source_count=int(cast(int, row[4])),
                )
            )
        return {
            "data": data,
            "count": total,
            "active_count": active_total,
            "inactive_count": total - active_total,
            "page": {
                "number": current_page,
                "size": limit,
                "total": total,
                "total_pages": total_pages,
                "has_previous": current_page > 1,
                "has_next": current_page < total_pages,
            },
        }

    def create(self, payload: ManualProviderWrite) -> dict[str, Any]:
        provider = Provider(
            slug=payload.slug,
            name=payload.name,
            description=payload.description,
            headquarters=payload.headquarters,
            website_url=payload.website_url,
            brand_color=payload.brand_color.lower(),
            is_active=True,
        )
        self.session.add(provider)
        self.session.flush()
        self._event(
            provider,
            "manual_provider_created",
            payload.reason,
            previous=None,
            current=self._snapshot(provider),
        )
        self.session.commit()
        return self.get(provider.id)

    def update(self, provider_id: str, payload: ManualProviderWrite) -> dict[str, Any]:
        provider = self._get_provider(provider_id)
        if provider.slug != payload.slug:
            raise ManualCatalogError("A provider cannot change its stable slug")
        previous = self._snapshot(provider)
        provider.name = payload.name
        provider.description = payload.description
        provider.headquarters = payload.headquarters
        provider.website_url = payload.website_url
        provider.brand_color = payload.brand_color.lower()
        self._event(
            provider,
            "manual_provider_updated",
            payload.reason,
            previous=previous,
            current=self._snapshot(provider),
        )
        self.session.commit()
        return self.get(provider.id)

    def set_active(self, provider_id: str, *, active: bool, reason: str) -> dict[str, Any]:
        provider = self._get_provider(provider_id)
        if provider.is_active == active:
            return self.get(provider.id)
        previous = self._snapshot(provider)
        provider.is_active = active
        self._event(
            provider,
            "manual_provider_restored" if active else "manual_provider_invalidated",
            reason,
            previous=previous,
            current=self._snapshot(provider),
        )
        self.session.commit()
        return self.get(provider.id)

    def delete(self, provider_id: str, *, reason: str) -> None:
        provider = self._get_provider(provider_id)
        counts = self._relation_counts(provider.id)
        if any(counts.values()):
            raise ManualCatalogError(
                "Provider cannot be deleted while families, models, channels, or sources are linked"
            )
        self._event(
            provider,
            "manual_provider_deleted",
            reason,
            previous=self._snapshot(provider),
            current=None,
        )
        self.session.delete(provider)
        self.session.commit()

    def get(self, provider_id: str) -> dict[str, Any]:
        provider = self._get_provider(provider_id)
        counts = self._relation_counts(provider.id)
        return self._serialize(provider, **counts)

    def _get_provider(self, provider_id: str) -> Provider:
        provider = self.session.get(Provider, provider_id)
        if not provider:
            raise ManualCatalogError("Provider not found")
        return provider

    def _relation_counts(self, provider_id: str) -> dict[str, int]:
        return {
            "family_count": self._entity_count(ModelFamily, ModelFamily.provider_id, provider_id),
            "model_count": self._entity_count(ModelVersion, ModelVersion.provider_id, provider_id),
            "channel_count": self._entity_count(Channel, Channel.provider_id, provider_id),
            "source_count": self._entity_count(Source, Source.provider_id, provider_id),
        }

    def _event(
        self,
        provider: Provider,
        event_type: str,
        reason: str,
        *,
        previous: dict[str, Any] | None,
        current: dict[str, Any] | None,
    ) -> None:
        self.session.add(
            ChangeEvent(
                idempotency_key=f"manual:{uuid4().hex}",
                entity_type="provider",
                entity_id=provider.id,
                event_type=event_type,
                previous_value={"record": previous, "reason": reason} if previous else None,
                current_value=(
                    {"record": current, "reason": reason}
                    if current
                    else {"reason": reason}
                ),
                source_url=provider.website_url,
                confidence="high",
            )
        )

    @staticmethod
    def _count(entity: type[Any], provider_column: Any) -> Any:
        return (
            select(func.count())
            .select_from(entity)
            .where(provider_column == Provider.id)
            .correlate(Provider)
            .scalar_subquery()
        )

    def _entity_count(
        self, entity: type[Any], provider_column: Any, provider_id: str
    ) -> int:
        return int(
            self.session.scalar(
                select(func.count()).select_from(entity).where(provider_column == provider_id)
            )
            or 0
        )

    @staticmethod
    def _snapshot(provider: Provider) -> dict[str, Any]:
        return {
            "id": provider.id,
            "slug": provider.slug,
            "name": provider.name,
            "website_url": provider.website_url,
            "is_active": provider.is_active,
        }

    @staticmethod
    def _serialize(
        provider: Provider,
        *,
        family_count: int,
        model_count: int,
        channel_count: int,
        source_count: int,
    ) -> dict[str, Any]:
        return {
            "id": provider.id,
            "slug": provider.slug,
            "name": provider.name,
            "description": provider.description,
            "headquarters": provider.headquarters,
            "website_url": provider.website_url,
            "brand_color": provider.brand_color,
            "logo_url": provider_local_logo_url(provider.slug),
            "is_active": provider.is_active,
            "family_count": family_count,
            "model_count": model_count,
            "channel_count": channel_count,
            "source_count": source_count,
            "updated_at": provider.updated_at,
        }
