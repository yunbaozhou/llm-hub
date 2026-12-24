import hashlib
from dataclasses import dataclass
from pathlib import Path

from llm_hub.config import get_settings


@dataclass(frozen=True)
class StoredSnapshot:
    content_hash: str
    path: Path


class FileSnapshotStore:
    """Immutable local store; production deployments can replace this with an S3 adapter."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or get_settings().snapshot_directory

    def put(self, body: bytes) -> StoredSnapshot:
        content_hash = hashlib.sha256(body).hexdigest()
        path = self.root / content_hash[:2] / content_hash
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(body)
        return StoredSnapshot(content_hash=content_hash, path=path)

    def get(self, content_hash: str) -> bytes:
        return (self.root / content_hash[:2] / content_hash).read_bytes()

