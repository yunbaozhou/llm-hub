from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from llm_hub.connectors.base import Connector
from llm_hub.domain.enums import RunStatus
from llm_hub.models import CollectionRun, ModelVersion, Source
from llm_hub.pipeline.publisher import Publisher
from llm_hub.pipeline.snapshot import FileSnapshotStore
from llm_hub.pipeline.validation import validate_batch, validate_candidate


class PipelineRunner:
    def __init__(self, session: Session, snapshot_store: FileSnapshotStore | None = None) -> None:
        self.session = session
        self.snapshot_store = snapshot_store or FileSnapshotStore()

    def run(self, source: Source, connector: Connector) -> CollectionRun:
        run = CollectionRun(
            source_id=source.id,
            status=RunStatus.RUNNING.value,
            parser_version=connector.parser_version,
        )
        self.session.add(run)
        self.session.commit()
        try:
            result = connector.fetch(source.etag, source.last_modified)
            snapshot = self.snapshot_store.put(result.body)
            run.snapshot_hash = snapshot.content_hash
            if connector.monitor_only:
                source.etag = result.etag
                source.last_modified = result.last_modified
                source.last_success_at = datetime.now(timezone.utc)
                run.status = RunStatus.UNCHANGED.value
                self.session.commit()
                return self._finish(run)
            candidates = connector.parse(result)
            run.records_seen = len(candidates)
            previous_count = self.session.scalar(
                select(func.count()).select_from(ModelVersion).where(
                    ModelVersion.provider_id == source.provider_id
                )
            ) or 0
            issues = validate_batch(candidates, previous_count)
            for candidate in candidates:
                issues.extend(validate_candidate(candidate, source.official_domains))
            if issues:
                run.status = RunStatus.QUARANTINED.value
                run.error_message = "; ".join(f"{item.field}: {item.message}" for item in issues)
                self.session.commit()
                return self._finish(run)
            created, updated = Publisher(self.session).publish(source, candidates)
            source.etag = result.etag
            source.last_modified = result.last_modified
            run.status = (
                RunStatus.UNCHANGED.value if created == 0 and updated == 0 else RunStatus.SUCCEEDED.value
            )
            self.session.commit()
        except Exception as exc:
            self.session.rollback()
            run = self.session.get(CollectionRun, run.id)
            if run:
                run.status = RunStatus.FAILED.value
                run.error_message = str(exc)[:2000]
                self.session.commit()
            else:
                raise
        return self._finish(run)

    def _finish(self, run: CollectionRun) -> CollectionRun:
        run.finished_at = datetime.now(timezone.utc)
        self.session.commit()
        return run

