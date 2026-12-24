from enum import StrEnum


class LifecycleStatus(StrEnum):
    ANNOUNCED = "announced"
    PREVIEW = "preview"
    ACTIVE = "active"
    LEGACY = "legacy"
    DEPRECATED = "deprecated"
    RETIRED = "retired"
    UNKNOWN = "unknown"


class IdentifierType(StrEnum):
    FIXED = "fixed"
    ALIAS = "alias"
    CHANNEL = "channel"


class EvidenceConfidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ModelType(StrEnum):
    GENERATIVE = "generative"
    EMBEDDING = "embedding"
    RERANKER = "reranker"
    MODERATION = "moderation"
    IMAGE_GENERATION = "image_generation"
    AUDIO_GENERATION = "audio_generation"
    UNKNOWN = "unknown"


class Modality(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    FILE = "file"


class ModelCapabilityType(StrEnum):
    REASONING = "reasoning"
    MULTILINGUAL = "multilingual"


class OfferingFeatureType(StrEnum):
    TOOL_CALLING = "tool_calling"
    STRUCTURED_OUTPUT = "structured_output"
    STREAMING = "streaming"
    BATCH = "batch"
    PROMPT_CACHING = "prompt_caching"
    FINE_TUNING = "fine_tuning"


class AssessmentStatus(StrEnum):
    SUPPORTED = "supported"
    LIMITED = "limited"
    PREVIEW = "preview"
    UNSUPPORTED = "unsupported"


class EvidenceBasis(StrEnum):
    PROVIDER_DECLARED = "provider_declared"
    RULE_DERIVED = "rule_derived"
    EDITORIAL = "editorial"


class WeightAccess(StrEnum):
    OPEN = "open"
    RESTRICTED = "restricted"
    CLOSED = "closed"
    UNKNOWN = "unknown"


class UseCaseType(StrEnum):
    CODING = "coding"
    AGENT = "agent"
    RETRIEVAL = "retrieval"
    VISION_UNDERSTANDING = "vision_understanding"
    LONG_DOCUMENT = "long_document"


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    UNCHANGED = "unchanged"
    FAILED = "failed"
    QUARANTINED = "quarantined"

