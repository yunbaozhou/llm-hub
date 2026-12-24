from datetime import UTC, datetime, timedelta

from celery import Celery
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from llm_hub.catalog.lifecycle import apply_lifecycle_policy
from llm_hub.catalog.strength_rules import refresh_derived_strengths
from llm_hub.config import get_settings
from llm_hub.connectors.registry import ConnectorNotConfigured, connector_for
from llm_hub.database import SessionLocal
from llm_hub.models import Source
from llm_hub.pipeline.runner import PipelineRunner

settings = get_settings()
celery_app = Celery("llm_hub", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "catalog-source-scan": {
            "task": "llm_hub.tasks.scan_due_sources",
            "schedule": 900.0,
        },
        "catalog-lifecycle-policy": {
            "task": "llm_hub.tasks.apply_lifecycle",
            "schedule": 86400.0,
        },
    },
)


@celery_app.task(name="llm_hub.tasks.scan_due_sources")
def scan_due_sources() -> dict[str, int]:
    queued = 0
    skipped = 0
    with SessionLocal() as session:
        sources = session.scalars(
            select(Source).where(Source.enabled.is_(True)).options(selectinload(Source.provider))
        ).all()
        for source in sources:
            if source.last_success_at:
                last_success = source.last_success_at
                if last_success.tzinfo is None:
                    last_success = last_success.replace(tzinfo=UTC)
                if last_success > datetime.now(UTC) - timedelta(
                    minutes=source.schedule_minutes
                ):
                    skipped += 1
                    continue
            try:
                connector_for(source)
            except ConnectorNotConfigured:
                skipped += 1
                continue
            collect_source.delay(source.id)
            queued += 1
    return {"queued": queued, "skipped": skipped}


@celery_app.task(name="llm_hub.tasks.collect_source", autoretry_for=(OSError,), retry_backoff=True, max_retries=4)
def collect_source(source_id: str) -> dict[str, str | int]:
    with SessionLocal() as session:
        source = session.scalar(
            select(Source).where(Source.id == source_id).options(selectinload(Source.provider))
        )
        if source is None:
            return {"status": "missing_source", "records": 0}
        try:
            connector = connector_for(source)
        except ConnectorNotConfigured as exc:
            return {"status": "not_configured", "records": 0, "reason": str(exc)}
        run = PipelineRunner(session).run(source, connector)
        return {"status": run.status, "records": run.records_seen}



@celery_app.task(name="llm_hub.tasks.apply_lifecycle")
def apply_lifecycle() -> dict[str, int]:
    """Retire or deprecate models whose recorded date has passed, once a day."""
    with SessionLocal() as session:
        changes = apply_lifecycle_policy(session)
        if changes:
            refresh_derived_strengths(session)
        session.commit()
        return {"changed": len(changes)}
