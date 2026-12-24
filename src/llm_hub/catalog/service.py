from datetime import date, datetime
from typing import Any

from sqlalchemy import Select, String, and_, asc, cast, desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from llm_hub.api.pagination import Cursor, decode_cursor, encode_cursor
from llm_hub.catalog.intel import freshness, strength_briefs
from llm_hub.catalog.provider_metadata import provider_logo_url
from llm_hub.domain.enums import (
    LifecycleStatus,
    Modality,
    ModelCapabilityType,
    ModelType,
    OfferingFeatureType,
    UseCaseType,
    WeightAccess,
)
from llm_hub.models import (
    AliasBinding,
    ChangeEvent,
    Channel,
    FieldEvidence,
    ModelCapability,
    ModelFamily,
    ModelStrength,
    ModelVersion,
    Offering,
    OfferingFeature,
    OfferingPriceSchedule,
    Provider,
    Source,
)

SORT_FIELDS = {
    "verified_at": ModelVersion.verified_at,
    "release_date": ModelVersion.release_date,
    "first_seen_at": ModelVersion.first_seen_at,
    "updated_at": ModelVersion.updated_at,
    "display_name": ModelVersion.display_name,
}


def _provider_summary(provider: Provider) -> dict[str, str]:
    return {
        "id": provider.id,
        "slug": provider.slug,
        "name": provider.name,
        "logo_url": provider_logo_url(provider.slug, provider.website_url),
    }


def _family_summary(family: ModelFamily) -> dict[str, str]:
    return {"id": family.id, "slug": family.slug, "name": family.name}


def serialize_offering(offering: Offering) -> dict[str, Any]:
    return {
        "id": offering.id,
        "channel": offering.channel.slug,
        "channel_name": offering.channel.name,
        "api_model_id": offering.api_model_id,
        "id_type": offering.id_type,
        "status": offering.status,
        "features": [
            {
                "id": item.feature_id,
                "status": item.status,
                "basis": item.basis,
                "evidence_url": item.evidence_url,
                "verified_at": item.verified_at,
            }
            for item in sorted(offering.features, key=lambda feature: feature.feature_id)
        ],
        "pricing": [
            {
                "id": schedule.id,
                "currency": schedule.currency,
                "unit_tokens": schedule.unit_tokens,
                "effective_from": schedule.effective_from,
                "effective_to": schedule.effective_to,
                "verified_at": schedule.verified_at,
                "source_url": schedule.source.url,
                "tiers": [
                    {
                        "name": tier.name,
                        "conditions": tier.conditions or {},
                        "input_rate": tier.input_rate,
                        "cached_input_rate": tier.cached_input_rate,
                        "cache_write_rate": tier.cache_write_rate,
                        "cache_write_5m_rate": tier.cache_write_5m_rate,
                        "cache_write_1h_rate": tier.cache_write_1h_rate,
                        "output_rate": tier.output_rate,
                    }
                    for tier in sorted(schedule.tiers, key=lambda item: item.position)
                ],
            }
            for schedule in sorted(
                offering.price_schedules,
                key=lambda item: item.effective_from.isoformat()
                if item.effective_from
                else "",
                reverse=True,
            )
        ],
    }


def serialize_version(version: ModelVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "slug": version.slug,
        "provider": _provider_summary(version.provider),
        "family": _family_summary(version.family),
        "display_name": version.display_name,
        "version_name": version.version_name,
        "description": version.description,
        "release_date": version.release_date,
        "first_seen_at": version.first_seen_at,
        "lifecycle": {
            "status": version.lifecycle_status,
            "deprecated_at": version.deprecated_at,
            "retirement_at": version.retirement_at,
            "replaced_by": version.replaced_by,
        },
        "model_type": version.model_type,
        "offerings": [serialize_offering(item) for item in version.offerings],
        "capabilities": [
            {
                "id": item.capability_id,
                "status": item.status,
                "basis": item.basis,
                "evidence_url": item.evidence_url,
                "verified_at": item.verified_at,
            }
            for item in sorted(
                version.capabilities, key=lambda capability: capability.capability_id
            )
        ],
        "input_modalities": version.input_modalities,
        "output_modalities": version.output_modalities,
        "use_cases": version.use_cases or [],
        "limits": {
            "context_window": version.context_window,
            "max_output_tokens": version.max_output_tokens,
        },
        "parameters": {
            "total": version.total_parameters,
            "active": version.active_parameters,
        },
        "distribution": {
            "weight_access": version.weight_access,
            "license_name": version.license_name,
        },
        "confidence": version.confidence,
        "verified_at": version.verified_at,
        "strengths": strength_briefs(version),
        "freshness": freshness(version.verified_at),
    }


def serialize_change(change: ChangeEvent) -> dict[str, Any]:
    return {
        "id": change.id,
        "entity_type": change.entity_type,
        "entity_id": change.entity_id,
        "event_type": change.event_type,
        "field_name": change.field_name,
        "previous_value": change.previous_value,
        "current_value": change.current_value,
        "source_url": change.source_url,
        "effective_at": change.effective_at,
        "discovered_at": change.discovered_at,
        "confidence": change.confidence,
    }


class CatalogService:
    def __init__(self, session: Session):
        self.session = session

    def providers(self, q: str | None, limit: int, cursor: str | None) -> dict[str, Any]:
        model_count = func.count(ModelVersion.id).label("model_count")
        verified = func.max(ModelVersion.verified_at).label("last_verified_at")
        statement = (
            select(Provider, model_count, verified)
            .outerjoin(
                ModelVersion,
                and_(
                    ModelVersion.provider_id == Provider.id,
                    ModelVersion.is_active.is_(True),
                ),
            )
            .where(Provider.is_active.is_(True))
            .group_by(Provider.id)
            .order_by(asc(Provider.name), asc(Provider.id))
        )
        if q:
            statement = statement.where(Provider.name.ilike(f"%{q.strip()}%"))
        if cursor:
            decoded = decode_cursor(cursor)
            statement = statement.where(
                or_(
                    Provider.name > decoded.value,
                    and_(Provider.name == decoded.value, Provider.id > decoded.entity_id),
                )
            )
        rows = self.session.execute(statement.limit(limit + 1)).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        data = [
            {
                **_provider_summary(provider),
                "description": provider.description,
                "headquarters": provider.headquarters,
                "website_url": provider.website_url,
                "brand_color": provider.brand_color,
                "model_count": count,
                "last_verified_at": last_verified,
            }
            for provider, count, last_verified in rows
        ]
        next_cursor = encode_cursor(rows[-1][0].name, rows[-1][0].id) if has_more else None
        return self._page(data, limit, next_cursor, has_more)

    def provider_detail(self, slug: str) -> dict[str, Any] | None:
        provider = self.session.scalar(
            select(Provider).where(Provider.slug == slug, Provider.is_active.is_(True))
        )
        if not provider:
            return None

        versions = list(
            self.session.scalars(
                select(ModelVersion)
                .where(
                    ModelVersion.provider_id == provider.id,
                    ModelVersion.is_active.is_(True),
                )
                .options(
                    selectinload(ModelVersion.provider),
                    selectinload(ModelVersion.family),
                    selectinload(ModelVersion.capabilities),
                    selectinload(ModelVersion.offerings).selectinload(Offering.channel),
                    selectinload(ModelVersion.offerings).selectinload(Offering.features),
                    selectinload(ModelVersion.offerings)
                    .selectinload(Offering.price_schedules)
                    .selectinload(OfferingPriceSchedule.tiers),
                    selectinload(ModelVersion.offerings)
                    .selectinload(Offering.price_schedules)
                    .selectinload(OfferingPriceSchedule.source),
                )
                .order_by(desc(ModelVersion.release_date), asc(ModelVersion.display_name))
            ).all()
        )
        channels = list(
            self.session.scalars(
                select(Channel)
                .where(Channel.provider_id == provider.id)
                .order_by(asc(Channel.name))
            ).all()
        )
        families = list(
            self.session.scalars(
                select(ModelFamily)
                .where(ModelFamily.provider_id == provider.id)
                .order_by(asc(ModelFamily.name))
            ).all()
        )
        sources = list(
            self.session.scalars(
                select(Source)
                .where(Source.provider_id == provider.id, Source.enabled.is_(True))
                .order_by(desc(Source.priority), asc(Source.name))
            ).all()
        )
        last_verified_at = max(
            (item.verified_at for item in versions if item.verified_at), default=None
        )
        version_counts: dict[str, int] = {}
        for version in versions:
            version_counts[version.family_id] = version_counts.get(version.family_id, 0) + 1

        return {
            **_provider_summary(provider),
            "description": provider.description,
            "headquarters": provider.headquarters,
            "website_url": provider.website_url,
            "brand_color": provider.brand_color,
            "model_count": len(versions),
            "last_verified_at": last_verified_at,
            "channels": [
                {
                    "id": item.id,
                    "slug": item.slug,
                    "name": item.name,
                    "channel_type": item.channel_type,
                    "base_url": item.base_url,
                }
                for item in channels
            ],
            "families": [
                {
                    "id": item.id,
                    "slug": item.slug,
                    "name": item.name,
                    "description": item.description,
                    "version_count": version_counts.get(item.id, 0),
                }
                for item in families
            ],
            "models": [serialize_version(item) for item in versions],
            "sources": [
                {
                    "id": item.id,
                    "name": item.name,
                    "source_type": item.source_type,
                    "url": item.url,
                    "last_success_at": item.last_success_at,
                }
                for item in sources
            ],
        }

    def channels(self, provider: str | None, limit: int, cursor: str | None) -> dict[str, Any]:
        statement = (
            select(Channel)
            .join(Channel.provider)
            .options(selectinload(Channel.provider))
            .order_by(asc(Channel.name), asc(Channel.id))
        )
        if provider:
            statement = statement.where(Provider.slug == provider)
        statement = self._seek_name(statement, Channel.name, Channel.id, cursor)
        rows = list(self.session.scalars(statement.limit(limit + 1)).all())
        has_more = len(rows) > limit
        rows = rows[:limit]
        data = [
            {
                "id": item.id,
                "slug": item.slug,
                "name": item.name,
                "channel_type": item.channel_type,
                "base_url": item.base_url,
                "provider": _provider_summary(item.provider),
            }
            for item in rows
        ]
        next_cursor = encode_cursor(rows[-1].name, rows[-1].id) if has_more else None
        return self._page(data, limit, next_cursor, has_more)

    def families(self, provider: str | None, limit: int, cursor: str | None) -> dict[str, Any]:
        version_count = func.count(ModelVersion.id).label("version_count")
        statement = (
            select(ModelFamily, version_count)
            .join(ModelFamily.provider)
            .outerjoin(
                ModelVersion,
                and_(
                    ModelVersion.family_id == ModelFamily.id,
                    ModelVersion.is_active.is_(True),
                ),
            )
            .options(selectinload(ModelFamily.provider))
            .group_by(ModelFamily.id, Provider.id)
            .order_by(asc(ModelFamily.name), asc(ModelFamily.id))
        )
        if provider:
            statement = statement.where(Provider.slug == provider)
        if cursor:
            decoded = decode_cursor(cursor)
            statement = statement.where(
                or_(
                    ModelFamily.name > decoded.value,
                    and_(
                        ModelFamily.name == decoded.value,
                        ModelFamily.id > decoded.entity_id,
                    ),
                )
            )
        rows = self.session.execute(statement.limit(limit + 1)).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        data = [
            {
                **_family_summary(family),
                "description": family.description,
                "provider": _provider_summary(family.provider),
                "version_count": count,
            }
            for family, count in rows
        ]
        next_cursor = encode_cursor(rows[-1][0].name, rows[-1][0].id) if has_more else None
        return self._page(data, limit, next_cursor, has_more)

    def versions(
        self,
        *,
        q: str | None,
        provider: str | None,
        family: str | None,
        channel: str | None,
        statuses: list[str],
        model_types: list[str],
        capabilities: list[str],
        offering_features: list[str],
        input_modalities: list[str],
        output_modalities: list[str],
        use_cases: list[str],
        weight_access: list[str],
        strengths: list[str] | None = None,
        released_after: date | None,
        released_before: date | None,
        sort: str,
        limit: int,
        cursor: str | None,
    ) -> dict[str, Any]:
        descending = sort.startswith("-")
        sort_name = sort.removeprefix("-")
        sort_column = SORT_FIELDS[sort_name]
        statement = (
            select(ModelVersion)
            .join(ModelVersion.provider)
            .join(ModelVersion.family)
            .options(
                selectinload(ModelVersion.provider),
                selectinload(ModelVersion.family),
                selectinload(ModelVersion.capabilities),
                selectinload(ModelVersion.offerings).selectinload(Offering.channel),
                selectinload(ModelVersion.offerings).selectinload(Offering.features),
                selectinload(ModelVersion.offerings)
                .selectinload(Offering.price_schedules)
                .selectinload(OfferingPriceSchedule.tiers),
                selectinload(ModelVersion.offerings)
                .selectinload(Offering.price_schedules)
                .selectinload(OfferingPriceSchedule.source),
            )
            .where(ModelVersion.is_active.is_(True))
        )
        if q:
            search = f"%{q.strip()}%"
            statement = statement.where(
                or_(
                    ModelVersion.display_name.ilike(search),
                    ModelVersion.version_name.ilike(search),
                    ModelVersion.external_id.ilike(search),
                    ModelVersion.offerings.any(Offering.api_model_id.ilike(search)),
                )
            )
        if provider:
            statement = statement.where(Provider.slug == provider)
        if family:
            statement = statement.where(ModelFamily.slug == family)
        if channel:
            statement = statement.where(
                ModelVersion.offerings.any(
                    Offering.channel.has(Channel.slug == channel)
                )
            )
        if statuses:
            statement = statement.where(ModelVersion.lifecycle_status.in_(statuses))
        if model_types:
            statement = statement.where(ModelVersion.model_type.in_(model_types))
        if capabilities:
            for capability in capabilities:
                statement = statement.where(
                    ModelVersion.capabilities.any(
                        and_(
                            ModelCapability.capability_id == capability,
                            ModelCapability.status != "unsupported",
                        )
                    )
                )
        if offering_features:
            for feature in offering_features:
                statement = statement.where(
                    ModelVersion.offerings.any(
                        Offering.features.any(
                            and_(
                                OfferingFeature.feature_id == feature,
                                OfferingFeature.status != "unsupported",
                            )
                        )
                    )
                )
        for modality in input_modalities:
            statement = statement.where(
                cast(ModelVersion.input_modalities, String).like(f'%"{modality}"%')
            )
        for modality in output_modalities:
            statement = statement.where(
                cast(ModelVersion.output_modalities, String).like(f'%"{modality}"%')
            )
        if use_cases:
            for use_case in use_cases:
                statement = statement.where(
                    cast(ModelVersion.use_cases, String).like(f'%"id": "{use_case}"%')
                )
        if weight_access:
            statement = statement.where(ModelVersion.weight_access.in_(weight_access))
        for strength in strengths or []:
            statement = statement.where(
                ModelVersion.strengths.any(ModelStrength.dimension_id == strength)
            )
        if released_after:
            statement = statement.where(ModelVersion.release_date >= released_after)
        if released_before:
            statement = statement.where(ModelVersion.release_date <= released_before)
        if cursor:
            decoded = decode_cursor(cursor)
            statement = self._apply_version_cursor(
                statement, sort_column, decoded, descending, sort_name
            )
        order = desc if descending else asc
        # Missing sort values always come last, so keyset pagination stays total.
        statement = statement.order_by(
            asc(sort_column.is_(None)), order(sort_column), order(ModelVersion.id)
        )
        rows = list(self.session.scalars(statement.limit(limit + 1)).unique().all())
        has_more = len(rows) > limit
        rows = rows[:limit]
        data = [serialize_version(version) for version in rows]
        next_cursor = None
        if has_more:
            raw_value = getattr(rows[-1], sort_name)
            next_cursor = encode_cursor(raw_value or "", rows[-1].id)
        return self._page(data, limit, next_cursor, has_more)

    def version_detail(self, model_id: str) -> dict[str, Any] | None:
        statement = (
            select(ModelVersion)
            .where(
                ModelVersion.is_active.is_(True),
                or_(ModelVersion.id == model_id, ModelVersion.slug == model_id),
            )
            .options(
                selectinload(ModelVersion.provider),
                selectinload(ModelVersion.family),
                selectinload(ModelVersion.capabilities),
                selectinload(ModelVersion.offerings).selectinload(Offering.channel),
                selectinload(ModelVersion.offerings).selectinload(Offering.features),
                selectinload(ModelVersion.offerings)
                .selectinload(Offering.price_schedules)
                .selectinload(OfferingPriceSchedule.tiers),
                selectinload(ModelVersion.offerings)
                .selectinload(Offering.price_schedules)
                .selectinload(OfferingPriceSchedule.source),
                selectinload(ModelVersion.evidence).selectinload(FieldEvidence.source),
                selectinload(ModelVersion.alias_bindings).selectinload(AliasBinding.channel),
                selectinload(ModelVersion.lifecycle_events),
            )
        )
        version = self.session.scalar(statement)
        if not version:
            return None
        data = serialize_version(version)
        data["evidence"] = [
            {
                "id": item.id,
                "field_name": item.field_name,
                "raw_value": item.raw_value,
                "normalized_value": item.normalized_value,
                "source_location": item.source_location,
                "confidence": item.confidence,
                "verified_at": item.verified_at,
                "source_name": item.source.name,
                "source_url": item.source.url,
            }
            for item in sorted(version.evidence, key=lambda evidence: evidence.field_name)
        ]
        changes = self.session.scalars(
            select(ChangeEvent)
            .where(ChangeEvent.entity_id == version.id)
            .order_by(desc(ChangeEvent.discovered_at), desc(ChangeEvent.id))
            .limit(50)
        ).all()
        data["changes"] = [serialize_change(item) for item in changes]
        data["alias_bindings"] = [
            {
                "id": item.id,
                "alias": item.alias,
                "channel": item.channel.slug,
                "valid_from": item.valid_from,
                "valid_to": item.valid_to,
                "confirmed_at": item.confirmed_at,
                "source_url": item.source_url,
            }
            for item in sorted(
                version.alias_bindings, key=lambda binding: binding.valid_from, reverse=True
            )
        ]
        data["lifecycle_history"] = [
            {
                "id": item.id,
                "previous_status": item.previous_status,
                "current_status": item.current_status,
                "effective_at": item.effective_at,
                "discovered_at": item.discovered_at,
                "source_url": item.source_url,
            }
            for item in sorted(
                version.lifecycle_events,
                key=lambda event: event.discovered_at,
                reverse=True,
            )
        ]
        return data

    def offerings(
        self, channel: str | None, status: str | None, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        statement = (
            select(Offering)
            .join(Offering.channel)
            .join(Offering.model_version)
            .options(
                selectinload(Offering.channel).selectinload(Channel.provider),
                selectinload(Offering.model_version).selectinload(ModelVersion.family),
                selectinload(Offering.features),
                selectinload(Offering.price_schedules).selectinload(
                    OfferingPriceSchedule.tiers
                ),
                selectinload(Offering.price_schedules).selectinload(
                    OfferingPriceSchedule.source
                ),
            )
            .order_by(asc(Offering.api_model_id), asc(Offering.id))
            .where(ModelVersion.is_active.is_(True))
        )
        if channel:
            statement = statement.where(Channel.slug == channel)
        if status:
            statement = statement.where(Offering.status == status)
        statement = self._seek_name(statement, Offering.api_model_id, Offering.id, cursor)
        rows = list(self.session.scalars(statement.limit(limit + 1)).all())
        has_more = len(rows) > limit
        rows = rows[:limit]
        data = [
            {
                **serialize_offering(item),
                "provider": _provider_summary(item.channel.provider),
                "model_version": {
                    "id": item.model_version.id,
                    "slug": item.model_version.slug,
                    "name": item.model_version.display_name,
                },
            }
            for item in rows
        ]
        next_cursor = encode_cursor(rows[-1].api_model_id, rows[-1].id) if has_more else None
        return self._page(data, limit, next_cursor, has_more)

    def changes(
        self, since: datetime | None, event_type: str | None, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        statement = select(ChangeEvent).order_by(
            desc(ChangeEvent.discovered_at), desc(ChangeEvent.id)
        )
        if since:
            statement = statement.where(ChangeEvent.discovered_at >= since)
        if event_type:
            statement = statement.where(ChangeEvent.event_type == event_type)
        if cursor:
            decoded = decode_cursor(cursor)
            cursor_time = datetime.fromisoformat(decoded.value)
            statement = statement.where(
                or_(
                    ChangeEvent.discovered_at < cursor_time,
                    and_(
                        ChangeEvent.discovered_at == cursor_time,
                        ChangeEvent.id < decoded.entity_id,
                    ),
                )
            )
        rows = list(self.session.scalars(statement.limit(limit + 1)).all())
        has_more = len(rows) > limit
        rows = rows[:limit]
        data = [serialize_change(item) for item in rows]
        next_cursor = (
            encode_cursor(rows[-1].discovered_at.isoformat(), rows[-1].id) if has_more else None
        )
        return self._page(data, limit, next_cursor, has_more)

    def health(self) -> dict[str, Any]:
        providers = self.session.scalar(select(func.count()).select_from(Provider)) or 0
        versions = self.session.scalar(
            select(func.count())
            .select_from(ModelVersion)
            .where(ModelVersion.is_active.is_(True))
        ) or 0
        last_verified = self.session.scalar(
            select(func.max(ModelVersion.verified_at)).where(
                ModelVersion.is_active.is_(True)
            )
        )
        catalog_version = last_verified.isoformat() if last_verified else "empty"
        return {
            "status": "ok",
            "catalog_version": catalog_version,
            "providers": providers,
            "model_versions": versions,
            "last_verified_at": last_verified,
        }

    @staticmethod
    def _page(
        data: list[dict[str, Any]], limit: int, next_cursor: str | None, has_more: bool
    ) -> dict[str, Any]:
        return {
            "data": data,
            "page": {"next_cursor": next_cursor, "limit": limit, "has_more": has_more},
        }

    @staticmethod
    def _seek_name(
        statement: Select[Any], name_column: Any, id_column: Any, cursor: str | None
    ) -> Select[Any]:
        if not cursor:
            return statement
        decoded = decode_cursor(cursor)
        return statement.where(
            or_(
                name_column > decoded.value,
                and_(name_column == decoded.value, id_column > decoded.entity_id),
            )
        )

    @staticmethod
    def _apply_version_cursor(
        statement: Select[Any],
        sort_column: Any,
        cursor: Cursor,
        descending: bool,
        sort_name: str,
    ) -> Select[Any]:
        id_comparison = (
            ModelVersion.id < cursor.entity_id
            if descending
            else ModelVersion.id > cursor.entity_id
        )
        if not cursor.value:
            # The cursor row had no sort value, so only later rows of the null block remain.
            return statement.where(and_(sort_column.is_(None), id_comparison))
        cursor_value: Any = cursor.value
        if sort_name == "release_date":
            cursor_value = date.fromisoformat(cursor.value)
        elif sort_name in {"first_seen_at", "updated_at", "verified_at"}:
            cursor_value = datetime.fromisoformat(cursor.value)
        comparison = sort_column < cursor_value if descending else sort_column > cursor_value
        return statement.where(
            or_(
                comparison,
                and_(sort_column == cursor_value, id_comparison),
                sort_column.is_(None),
            )
        )


def validate_statuses(statuses: list[str]) -> list[str]:
    allowed = {item.value for item in LifecycleStatus}
    invalid = sorted(set(statuses) - allowed)
    if invalid:
        raise ValueError(f"Unsupported lifecycle status: {', '.join(invalid)}")
    return statuses


def validate_model_types(values: list[str]) -> list[str]:
    return _validate_values("model type", values, {item.value for item in ModelType})


def validate_capabilities(values: list[str]) -> list[str]:
    return _validate_values(
        "model capability", values, {item.value for item in ModelCapabilityType}
    )


def validate_offering_features(values: list[str]) -> list[str]:
    return _validate_values(
        "offering feature", values, {item.value for item in OfferingFeatureType}
    )


def validate_modalities(values: list[str]) -> list[str]:
    return _validate_values("modality", values, {item.value for item in Modality})


def validate_use_cases(values: list[str]) -> list[str]:
    return _validate_values("use case", values, {item.value for item in UseCaseType})


def validate_weight_access(values: list[str]) -> list[str]:
    return _validate_values("weight access", values, {item.value for item in WeightAccess})


def _validate_values(label: str, values: list[str], allowed: set[str]) -> list[str]:
    invalid = sorted(set(values) - allowed)
    if invalid:
        raise ValueError(f"Unsupported {label}: {', '.join(invalid)}")
    return values

