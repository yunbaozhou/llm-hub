from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from llm_hub.api.admin_schemas import ManualModelWrite
from llm_hub.catalog.provider_metadata import provider_local_logo_url
from llm_hub.models import (
    ChangeEvent,
    Channel,
    FieldEvidence,
    LifecycleEvent,
    ModelFamily,
    ModelVersion,
    Offering,
    Provider,
    Source,
)

ADMIN_SORTS = {
    "-updated_at": desc(ModelVersion.updated_at),
    "updated_at": asc(ModelVersion.updated_at),
    "-release_date": desc(ModelVersion.release_date),
    "release_date": asc(ModelVersion.release_date),
    "display_name": asc(ModelVersion.display_name),
    "-display_name": desc(ModelVersion.display_name),
    "lifecycle_status": asc(ModelVersion.lifecycle_status),
}

EVIDENCE_FIELDS = (
    "display_name",
    "version_name",
    "release_date",
    "lifecycle_status",
    "model_type",
    "context_window",
    "max_output_tokens",
    "total_parameters",
    "active_parameters",
    "input_modalities",
    "output_modalities",
    "weight_access",
    "license_name",
    "api_model_id",
)


class ManualCatalogError(ValueError):
    pass


class ManualCatalogService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def options(self) -> dict[str, list[dict[str, Any]]]:
        providers = self.session.scalars(
            select(Provider).order_by(asc(Provider.name))
        ).all()
        families = self.session.scalars(
            select(ModelFamily).order_by(asc(ModelFamily.name))
        ).all()
        channels = self.session.scalars(
            select(Channel).order_by(asc(Channel.name))
        ).all()
        sources = self.session.scalars(
            select(Source)
            .where(Source.enabled.is_(True))
            .order_by(desc(Source.priority), asc(Source.name))
        ).all()
        return {
            "providers": [
                {
                    "id": item.id,
                    "name": item.name,
                    "slug": item.slug,
                    "is_active": item.is_active,
                }
                for item in providers
            ],
            "families": [
                {"id": item.id, "provider_id": item.provider_id, "name": item.name}
                for item in families
            ],
            "channels": [
                {"id": item.id, "provider_id": item.provider_id, "name": item.name}
                for item in channels
            ],
            "sources": [
                {
                    "id": item.id,
                    "provider_id": item.provider_id,
                    "name": item.name,
                    "url": item.url,
                }
                for item in sources
            ],
        }

    def list_models(
        self,
        *,
        q: str | None,
        provider_id: str | None,
        publication: str,
        sort: str,
        page: int,
        limit: int,
    ) -> dict[str, Any]:
        if sort not in ADMIN_SORTS:
            raise ManualCatalogError("Unsupported admin sort field")
        statement = select(ModelVersion)
        if q:
            pattern = f"%{q.strip()}%"
            statement = statement.where(
                or_(
                    ModelVersion.display_name.ilike(pattern),
                    ModelVersion.version_name.ilike(pattern),
                    ModelVersion.external_id.ilike(pattern),
                    ModelVersion.offerings.any(Offering.api_model_id.ilike(pattern)),
                )
            )
        if provider_id:
            statement = statement.where(ModelVersion.provider_id == provider_id)
        if publication == "active":
            statement = statement.where(ModelVersion.is_active.is_(True))
        elif publication == "inactive":
            statement = statement.where(ModelVersion.is_active.is_(False))
        elif publication != "all":
            raise ManualCatalogError("Unsupported publication filter")

        total = int(
            self.session.scalar(
                select(func.count()).select_from(statement.order_by(None).subquery())
            )
            or 0
        )
        active_total = int(
            self.session.scalar(
                select(func.count()).select_from(
                    statement.where(ModelVersion.is_active.is_(True))
                    .order_by(None)
                    .subquery()
                )
            )
            or 0
        )
        total_pages = max(1, (total + limit - 1) // limit)
        current_page = min(page, total_pages)
        statement = (
            statement.options(
                selectinload(ModelVersion.provider),
                selectinload(ModelVersion.family),
                selectinload(ModelVersion.offerings).selectinload(Offering.channel),
            )
            .order_by(desc(ModelVersion.is_active), ADMIN_SORTS[sort], asc(ModelVersion.id))
            .offset((current_page - 1) * limit)
            .limit(limit)
        )
        rows = self.session.scalars(statement).unique().all()
        return {
            "data": [self._serialize(item) for item in rows],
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

    def create(self, payload: ManualModelWrite) -> dict[str, Any]:
        provider, family, source, channel = self._relations(payload)
        now = datetime.now(UTC)
        version = ModelVersion(
            provider_id=provider.id,
            family_id=family.id,
            external_id=payload.external_id,
            slug=payload.slug,
            display_name=payload.display_name,
            version_name=payload.version_name,
            description=payload.description,
            release_date=payload.release_date,
            first_seen_at=now,
            verified_at=now,
            lifecycle_status=payload.lifecycle_status.value,
            model_type=payload.model_type.value,
            context_window=payload.context_window,
            max_output_tokens=payload.max_output_tokens,
            total_parameters=payload.total_parameters,
            active_parameters=payload.active_parameters,
            input_modalities=[item.value for item in payload.input_modalities],
            output_modalities=[item.value for item in payload.output_modalities],
            weight_access=payload.weight_access.value,
            license_name=payload.license_name,
            use_cases=[],
            confidence="high",
            is_active=True,
        )
        version.offerings.append(
            Offering(
                channel_id=channel.id,
                api_model_id=payload.api_model_id,
                id_type=payload.id_type.value,
                status=payload.offering_status.value,
                valid_from=now,
            )
        )
        self.session.add(version)
        self.session.flush()
        self._record_evidence(version, source, payload, now)
        self.session.add(
            LifecycleEvent(
                model_version_id=version.id,
                previous_status=None,
                current_status=version.lifecycle_status,
                effective_at=now,
                source_url=source.url,
            )
        )
        self._event(
            version,
            "manual_model_created",
            payload.reason,
            source.url,
            previous=None,
            current=self._snapshot(version),
        )
        self.session.commit()
        return self.get(version.id)

    def update(self, model_id: str, payload: ManualModelWrite) -> dict[str, Any]:
        version = self._get_model(model_id)
        provider, family, source, channel = self._relations(payload)
        if version.provider_id != provider.id:
            raise ManualCatalogError("A model version cannot be moved to another provider")
        previous = self._snapshot(version)
        previous_status = version.lifecycle_status
        now = datetime.now(UTC)
        version.provider_id = provider.id
        version.family_id = family.id
        version.external_id = payload.external_id
        version.slug = payload.slug
        version.display_name = payload.display_name
        version.version_name = payload.version_name
        version.description = payload.description
        version.release_date = payload.release_date
        version.lifecycle_status = payload.lifecycle_status.value
        version.model_type = payload.model_type.value
        version.context_window = payload.context_window
        version.max_output_tokens = payload.max_output_tokens
        version.total_parameters = payload.total_parameters
        version.active_parameters = payload.active_parameters
        version.input_modalities = [item.value for item in payload.input_modalities]
        version.output_modalities = [item.value for item in payload.output_modalities]
        version.weight_access = payload.weight_access.value
        version.license_name = payload.license_name
        version.verified_at = now
        offering = self._offering(version, payload.offering_id)
        if offering is None:
            offering = Offering(model_version_id=version.id, valid_from=now)
            self.session.add(offering)
        offering.channel_id = channel.id
        offering.api_model_id = payload.api_model_id
        offering.id_type = payload.id_type.value
        offering.status = payload.offering_status.value
        self.session.flush()
        self._record_evidence(version, source, payload, now)
        if previous_status != version.lifecycle_status:
            self.session.add(
                LifecycleEvent(
                    model_version_id=version.id,
                    previous_status=previous_status,
                    current_status=version.lifecycle_status,
                    effective_at=now,
                    source_url=source.url,
                )
            )
        self._event(
            version,
            "manual_model_updated",
            payload.reason,
            source.url,
            previous=previous,
            current=self._snapshot(version),
        )
        self.session.commit()
        return self.get(version.id)

    def set_active(self, model_id: str, *, active: bool, reason: str) -> dict[str, Any]:
        version = self._get_model(model_id)
        if version.is_active == active:
            return self.get(version.id)
        previous = self._snapshot(version)
        version.is_active = active
        self._event(
            version,
            "manual_model_restored" if active else "manual_model_invalidated",
            reason,
            None,
            previous=previous,
            current=self._snapshot(version),
        )
        self.session.commit()
        return self.get(version.id)

    def delete(self, model_id: str, *, reason: str) -> None:
        version = self._get_model(model_id)
        previous = self._snapshot(version)
        self._event(
            version,
            "manual_model_deleted",
            reason,
            None,
            previous=previous,
            current=None,
        )
        self.session.delete(version)
        self.session.commit()

    def get(self, model_id: str) -> dict[str, Any]:
        statement = (
            select(ModelVersion)
            .where(ModelVersion.id == model_id)
            .options(
                selectinload(ModelVersion.provider),
                selectinload(ModelVersion.family),
                selectinload(ModelVersion.offerings).selectinload(Offering.channel),
            )
        )
        version = self.session.scalar(statement)
        if not version:
            raise ManualCatalogError("Model version not found")
        return self._serialize(version)

    def _relations(
        self, payload: ManualModelWrite
    ) -> tuple[Provider, ModelFamily, Source, Channel]:
        provider = self.session.get(Provider, payload.provider_id)
        family = self.session.get(ModelFamily, payload.family_id)
        source = self.session.get(Source, payload.source_id)
        channel = self.session.get(Channel, payload.channel_id)
        if not provider or not family or not source or not channel:
            raise ManualCatalogError("Provider, family, source, or channel does not exist")
        if not provider.is_active:
            raise ManualCatalogError("Inactive providers cannot receive manual records")
        if not source.enabled:
            raise ManualCatalogError("Disabled sources cannot support manual records")
        if any(
            item.provider_id != provider.id for item in (family, source, channel)
        ):
            raise ManualCatalogError("Family, source, and channel must belong to the provider")
        return provider, family, source, channel

    def _get_model(self, model_id: str) -> ModelVersion:
        version = self.session.get(ModelVersion, model_id)
        if not version:
            raise ManualCatalogError("Model version not found")
        return version

    @staticmethod
    def _offering(version: ModelVersion, offering_id: str | None) -> Offering | None:
        if offering_id:
            return next((item for item in version.offerings if item.id == offering_id), None)
        return version.offerings[0] if version.offerings else None

    def _record_evidence(
        self,
        version: ModelVersion,
        source: Source,
        payload: ManualModelWrite,
        verified_at: datetime,
    ) -> None:
        values = payload.model_dump(mode="json")
        for field_name in EVIDENCE_FIELDS:
            value = values.get(field_name)
            normalized = str(value) if value is not None else None
            evidence = self.session.scalar(
                select(FieldEvidence).where(
                    FieldEvidence.model_version_id == version.id,
                    FieldEvidence.field_name == field_name,
                    FieldEvidence.source_id == source.id,
                )
            )
            if evidence is None:
                evidence = FieldEvidence(
                    model_version_id=version.id,
                    source_id=source.id,
                    field_name=field_name,
                )
                self.session.add(evidence)
            evidence.raw_value = normalized
            evidence.normalized_value = normalized
            evidence.source_location = source.url
            evidence.parser_version = "manual-admin-v1"
            evidence.confidence = "high"
            evidence.verified_at = verified_at

    def _event(
        self,
        version: ModelVersion,
        event_type: str,
        reason: str,
        source_url: str | None,
        *,
        previous: dict[str, Any] | None,
        current: dict[str, Any] | None,
    ) -> None:
        self.session.add(
            ChangeEvent(
                idempotency_key=f"manual:{uuid4().hex}",
                entity_type="model_version",
                entity_id=version.id,
                event_type=event_type,
                previous_value={"record": previous, "reason": reason} if previous else None,
                current_value=(
                    {"record": current, "reason": reason}
                    if current
                    else {"reason": reason}
                ),
                source_url=source_url,
                confidence="high",
            )
        )

    @staticmethod
    def _snapshot(version: ModelVersion) -> dict[str, Any]:
        return {
            "id": version.id,
            "display_name": version.display_name,
            "version_name": version.version_name,
            "lifecycle_status": version.lifecycle_status,
            "is_active": version.is_active,
        }

    @staticmethod
    def _serialize(version: ModelVersion) -> dict[str, Any]:
        offering = version.offerings[0] if version.offerings else None
        return {
            "id": version.id,
            "provider_id": version.provider_id,
            "provider_name": version.provider.name,
            "provider_slug": version.provider.slug,
            "provider_brand_color": version.provider.brand_color,
            "provider_logo_url": provider_local_logo_url(version.provider.slug),
            "family_id": version.family_id,
            "family_name": version.family.name,
            "external_id": version.external_id,
            "slug": version.slug,
            "display_name": version.display_name,
            "version_name": version.version_name,
            "description": version.description,
            "release_date": version.release_date,
            "lifecycle_status": version.lifecycle_status,
            "model_type": version.model_type,
            "context_window": version.context_window,
            "max_output_tokens": version.max_output_tokens,
            "total_parameters": version.total_parameters,
            "active_parameters": version.active_parameters,
            "input_modalities": version.input_modalities or [],
            "output_modalities": version.output_modalities or [],
            "weight_access": version.weight_access,
            "license_name": version.license_name,
            "is_active": version.is_active,
            "verified_at": version.verified_at,
            "updated_at": version.updated_at,
            "offering": {
                "id": offering.id,
                "channel_id": offering.channel_id,
                "channel_name": offering.channel.name,
                "api_model_id": offering.api_model_id,
                "id_type": offering.id_type,
                "status": offering.status,
            }
            if offering
            else None,
        }
